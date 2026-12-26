"""Public complaint page: a complaint typed in English or Tamil, or spoken, becomes a ticket and starts the automatic workflow.

  recording -> text on this computer -> the citizen reads and corrects it -> ticket -> import -> run
Kept as evidence: the recording exactly as received, the text the computer made, and the text the citizen approved.
The page never shows findings of an investigation, only how far the complaint is.
"""
import csv
import json
import os
import re
import secrets
import shutil
import threading
import time
import uuid
from datetime import datetime

from . import config, pipeline, rules, runs, store, tamil

LONGEST, MAX_AUDIO, MAX_TEXT = 300, 25 * 1024 * 1024, 6000
WHO = "Public portal"
MODEL = config.VENV / "speech" / "ada-stt-tamil-244m"
AUDIO, HITS, LOCK, ONE = {}, {}, threading.Lock(), threading.Lock()
TYPES = {"wav", "mp3", "m4a", "aac", "ogg", "oga", "opus", "webm", "flac", "mp4", "3gp", "amr"}
STEPS = dict.fromkeys(("extract", "capture", "domain", "refs", "intel", "infra", "payment", "risk", "classify", "notice", "pdf", "txt", "zip"), True)


NOTICE = "2026-12-23"  # version of the privacy notice a citizen agrees to; change it together with web/legal.js
OFFICE = {"office": "Cyber Crime Wing, Tamil Nadu", "address": "Cyber Crime Wing Administrative Building, Police Training College Complex, Ashok Nagar, Chennai 600083", "phone": "", "email": "",
          "officer": "", "officer_post": "", "officer_phone": "", "officer_email": ""}
KINDS = ("correct", "delete", "withdraw", "copy", "grievance")


def office():
    """Name and address for the footer, and the grievance officer. Nothing is invented: an empty officer is shown as not yet named."""
    return {**OFFICE, **store.get_setting("office", {}), "notice": NOTICE, "demo": bool(config.demo_hosts())}


def save_office(b):
    new = {k: _line(b, k, 300, "The entry") for k in OFFICE}
    if not new["office"] or not new["address"]:
        raise ValueError("Name and address are needed.")
    for k in ("email", "officer_email"):
        if new[k] and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]{2,}", new[k]):
            raise ValueError("This is not an email address: " + new[k])
    store.set_setting("office", new)
    store.system_log("office_changed", new)
    return office()


def ask(b, addr):
    """A citizen asks to correct, delete or see the data of a complaint, withdraws consent or complains. An officer answers; nothing is deleted by itself."""
    _open("request", addr, 10)
    t = store.one("SELECT ticket,case_id FROM tickets WHERE ticket=?", str(b.get("ticket") or "").strip().upper())
    if not t:
        raise KeyError("No complaint has this ticket number.")
    if b.get("kind") not in KINDS:
        raise ValueError("Choose what you want.")
    text = _line(b, "text", 1000, "The text")
    if store.one("SELECT COUNT(*) AS n FROM requests WHERE ticket=? AND done IS NULL", t["ticket"])["n"] >= 5:
        raise ValueError("Earlier requests for this ticket are still open.")
    store.run("INSERT INTO requests(ticket,kind,text,created) VALUES(?,?,?,?)", t["ticket"], b["kind"], text, store.now())
    store.audit(t["case_id"], WHO, "data_request", {"ticket": t["ticket"], "kind": b["kind"]})
    return {"ok": True}


def answered(i, answer, who):
    r = store.one("SELECT r.*, t.case_id FROM requests r JOIN tickets t ON t.ticket=r.ticket WHERE r.id=?", i)
    if not r:
        raise KeyError("Not found")
    answer = " ".join(str(answer or "").split())[:500]
    if not answer:
        raise ValueError("Write the answer.")
    store.run("UPDATE requests SET answer=?, done=?, done_by=? WHERE id=?", answer, store.now(), who, i)
    store.audit(r["case_id"], who, "data_request_answered", {"ticket": r["ticket"], "kind": r["kind"], "answer": answer})
    return {"ok": True}


def on():
    return bool(store.get_setting("portal_on", bool(config.demo_hosts())))


def _open(kind, addr, most):
    """Only a simple brake against flooding: a number of requests per hour for each address and in total."""
    if not on():
        raise ValueError("The complaint page is switched off.")
    now = time.time()
    with LOCK:
        for key, n in ((kind + addr, most), (kind, most * 10)):
            h = HITS[key] = [t for t in HITS.get(key, []) if t > now - 3600]
            if len(h) >= n:
                raise ValueError("Too many requests in one hour. Please try again later, or call 1930.")
        for key in (kind + addr, kind):
            HITS[key].append(now)
        if len(HITS) > 5000:
            for key in [k for k, v in HITS.items() if not v or v[-1] < now - 3600]:
                del HITS[key]


def _clear():
    """Recordings that were never registered are removed after two hours."""
    for i, a in list(AUDIO.items()):
        if a["time"] < time.time() - 7200:
            AUDIO.pop(i, None)
            shutil.rmtree(a["dir"], ignore_errors=True)


def hear(staged, name, language, addr):
    d = config.DATA / "tmp" / ("portal_" + uuid.uuid4().hex)
    try:
        _open("audio", addr, 20)
        ext = name.rsplit(".", 1)[-1].lower()
        if ext not in TYPES:
            raise ValueError("Use a sound file: WAV, MP3, M4A, OGG or WebM.")
        if staged.stat().st_size > MAX_AUDIO:
            raise ValueError("The recording is larger than 25 MB.")
        if language not in ("ta", "en"):
            raise ValueError("Choose Tamil or English.")
        if sum(a["state"] == "working" for a in AUDIO.values()) >= 5:
            raise ValueError("Several recordings are being written down now. Please try again in a few minutes.")
        _clear()
        d.mkdir(parents=True)
        os.replace(staged, d / ("recording." + ext))
    finally:
        staged.unlink(missing_ok=True)
    i = secrets.token_urlsafe(18)
    AUDIO[i] = {"dir": d, "file": d / ("recording." + ext), "language": language, "state": "working", "time": time.time()}

    def go():
        a = AUDIO[i]
        try:
            with ONE:  # one model in memory at a time
                r = pipeline.worker_json("speech", stdin=json.dumps({"audio": str(a["file"]), "language": language, "model": str(MODEL), "longest": LONGEST}), timeout=900)
            a.update(state="done", text=r["text"], clear=r["clear"], seconds=r["seconds"])
        except Exception as e:
            a.update(state="failed", error=getattr(e, "error", str(e)))
    threading.Thread(target=go, daemon=True).start()
    return {"id": i}


def heard(i):
    a = AUDIO.get(i)
    if not a:
        raise KeyError("This recording is no longer here. Please record again.")
    out = {k: a[k] for k in ("state", "text", "clear", "seconds", "error") if k in a}
    if a["state"] == "done":
        out["text"] = rules.spoken(tamil.spoken_address(a["text"]))  # "shop dot com" is shown as shop.com, so that it can be checked
        out["websites"] = websites(a["text"])
    return out


def websites(text):
    ents, _ = rules.extract(rules.spoken(tamil.spoken_address(text)))
    return list(dict.fromkeys(e["value"] for e in ents if e["type"] in ("url", "domain") and not any(e["value"] != o["value"] and e["value"] in o["value"] for o in ents if o["type"] == "url")))[:5]


def _line(b, key, most, name):
    v = " ".join(str(b.get(key) or "").split())
    if len(v) > most:
        raise ValueError("%s is too long." % name)
    return v


def register(b, addr):
    if b.get("consent") != NOTICE:
        raise ValueError("Tick the consent first.")
    text = str(b.get("text") or "").replace("\0", "").strip()
    if len(text) < 20:
        raise ValueError("Please describe what happened in at least 20 characters.")
    if len(text) > MAX_TEXT:
        raise ValueError("The description is longer than %d characters." % MAX_TEXT)
    name, mobile = _line(b, "name", 80, "The name"), re.sub(r"[\s-]", "", _line(b, "mobile", 20, "The mobile number"))
    if mobile and not re.fullmatch(r"(?:\+?91|0)?[6-9]\d{9}", mobile):
        raise ValueError("The mobile number is not an Indian mobile number.")
    site = _line(b, "website", 500, "The website address")
    if site and not websites(site):
        raise ValueError("This is not a website address. Write it as example.com, or leave the field empty.")
    amount = _line(b, "amount", 20, "The amount").replace(",", "")
    if amount and not re.fullmatch(r"\d{1,12}(?:\.\d{1,2})?", amount):
        raise ValueError("Write the amount in digits only.")
    a = None
    if b.get("audio"):
        a = AUDIO.get(str(b["audio"]))
        if not a:
            raise ValueError("This recording is no longer here. Please record again.")
        if a["state"] != "done":
            raise ValueError("The recording has not been written down yet.")
    _open("ticket", addr, 20)
    if b.get("audio") and not AUDIO.pop(str(b["audio"]), None):
        raise ValueError("This recording was already registered.")
    lang = "ta" if re.search(r"[\u0b80-\u0bff]", text) else "en"
    day = datetime.now()
    ticket = "CP-%s-%s" % (day.strftime("%Y%m%d"), "".join(secrets.choice("23456789ABCDEFGHJKMNPQRSTUVWXYZ") for _ in range(8)))
    with LOCK:
        key = "portal_case_" + day.strftime("%Y%m%d")
        cid = store.get_setting(key)
        if not cid or not store.one("SELECT 1 AS x FROM cases WHERE id=?", cid):
            cid = store.create_case("Public portal " + day.strftime("%d.%m.%Y"), WHO, "Complaints registered on the public page")
            store.set_setting(key, cid)
    staged = config.STAGING / uuid.uuid4().hex
    row = {"acknowledgement_no": ticket, "complaint_date": day.strftime("%Y-%m-%d"), "complainant_name": name, "complainant_mobile": mobile, "suspect_url": site, "amount_lost": amount, "crime_additional_information": text}
    with open(staged, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerows([list(row), list(row.values())])
    tid = store.run("INSERT INTO tickets(ticket,case_id,state,language,spoken,created,consent) VALUES(?,?,?,?,?,?,?)", ticket, cid, "received", lang, int(bool(a)), store.now(), NOTICE + " " + store.now())
    store.audit(cid, WHO, "complaint_registered", {"ticket": ticket, "consent_to_notice": NOTICE, "language": lang, "spoken": bool(a), "text_changed_by_citizen": bool(a) and a["text"].strip() != text})
    threading.Thread(target=_work, args=(tid, ticket, cid, staged, a), daemon=True).start()
    return {"ticket": ticket}


def _keep(cid, ticket, a):
    """Evidence, stored unchanged, hashed and sealed: the recording and what the computer heard.

    The machine's text is not part of the imported complaint: a misheard address in it would be examined.
    """
    text = a["dir"] / "text.txt"
    text.write_text(a["text"], encoding="utf-8")
    for f, name in ((a["file"], "%s_recording%s" % (ticket, a["file"].suffix)), (text, ticket + "_machine_text.txt")):
        dest = store.free_path(store.case_dir(cid) / "files", name)
        shutil.move(str(f), dest)
        sha = store.sha256_file(dest)
        sid = pipeline.new_source(cid, name, "audio", "files", "custom", "rules", dest)
        store.update("sources", sid, sha256=sha, size=dest.stat().st_size, status="processed")
        store.audit(cid, WHO, "file_received", {"source": sid, "name": name, "sha256": sha})
        err = pipeline.seal(cid, sid, [(name, dest, sha)])
        if err:
            store.audit(cid, WHO, "sealing_failed", {"source": sid, "error": err})
    shutil.rmtree(a["dir"], ignore_errors=True)


def _work(tid, ticket, cid, staged, a):
    try:
        if a:
            _keep(cid, ticket, a)
        sid = pipeline.import_file(cid, ticket + ".csv", staged, "data", "ncrp", "rules", wait=True)
        c = store.one("SELECT id FROM complaints WHERE case_id=? AND ref=? ORDER BY id DESC LIMIT 1", cid, ticket)
        if not c:
            src = store.one("SELECT status FROM sources WHERE case_id=? AND name=?", cid, ticket + ".csv")
            raise RuntimeError("The complaint could not be imported (%s)." % (src and src["status"]))
        store.update("tickets", tid, complaint_id=c["id"])
        r = runs.create([(cid, c["id"])], STEPS, WHO)
        store.update("tickets", tid, run_id=r["runs"][0], state="started")
    except Exception as e:
        store.update("tickets", tid, state="problem", error=str(e)[:300])
        store.audit(cid, WHO, "portal_problem", {"ticket": ticket, "error": str(e)[:300]})


def progress(t):
    """0 received, 1 being analysed, 2 waits for an officer, 3 checked by an officer"""
    if t["state"] != "started":
        return 0
    r = store.one("SELECT status FROM runs WHERE id=?", t["run_id"])
    if not r or r["status"] in ("queued", "running"):
        return 1
    ids = [x["site_id"] for x in store.rows("SELECT site_id FROM site_complaints WHERE complaint_id=?", t["complaint_id"])]
    done = ids and all(store.one("SELECT 1 AS x FROM reviews WHERE site_id=?", i) for i in ids)
    return 3 if done else 2


def status(ticket, addr):
    _open("status", addr, 600)
    t = store.one("SELECT * FROM tickets WHERE ticket=?", ticket.strip().upper())
    if not t:
        raise KeyError("No complaint has this ticket number.")
    return {"ticket": t["ticket"], "registered": t["created"], "progress": progress(t),
            "requests": store.rows("SELECT kind,created,answer,done FROM requests WHERE ticket=? ORDER BY id", t["ticket"])}


def tickets():
    out = store.rows("SELECT t.*, (SELECT status FROM runs r WHERE r.id=t.run_id) AS run, (SELECT COUNT(*) FROM site_complaints s WHERE s.complaint_id=t.complaint_id) AS sites FROM tickets t ORDER BY t.id DESC LIMIT 200")
    return [{**t, "progress": progress(t)} for t in out]


_waiting = []


def before():
    """Called before interrupted imports start again: remember which complaints were waiting for one."""
    _waiting[:] = store.rows("SELECT * FROM tickets WHERE state='received'")


def _again(t):
    try:
        for _ in range(1200):
            src = store.one("SELECT status FROM sources WHERE case_id=? AND name=? ORDER BY id DESC LIMIT 1", t["case_id"], t["ticket"] + ".csv")
            if not src or src["status"] != "processing":
                break
            time.sleep(.5)
        c = store.one("SELECT id FROM complaints WHERE case_id=? AND ref=? ORDER BY id DESC LIMIT 1", t["case_id"], t["ticket"])
        if not c:
            raise RuntimeError("The app was closed while this complaint was being imported. Start it from its case.")
        old = store.one("SELECT id FROM runs WHERE case_id=? AND complaint_id=? ORDER BY id DESC LIMIT 1", t["case_id"], c["id"])
        rid = old["id"] if old else runs.create([(t["case_id"], c["id"])], STEPS, WHO)["runs"][0]
        store.update("tickets", t["id"], complaint_id=c["id"], run_id=rid, state="started")
    except Exception as e:
        store.update("tickets", t["id"], state="problem", error=str(e)[:300])


def resume():
    """After a restart: complaints whose import was interrupted go on by themselves."""
    for t in _waiting:
        threading.Thread(target=_again, args=(t,), daemon=True).start()
    for d in (config.DATA / "tmp").glob("portal_*"):
        shutil.rmtree(d, ignore_errors=True)
