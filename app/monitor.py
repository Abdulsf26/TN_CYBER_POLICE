"""Live monitoring: a separate list of websites that are looked at again and again for the changes a person ticked.

How a check works (ideas taken from changedetection.io, Uptime Kuma and tlswatch):
- one website at a time, and only the lookups the ticked items need;
- a first look that differs is not believed: the website is looked at a second time, and only what both looks show is an alert;
- no alert when this computer itself is offline;
- the time of the next check is varied a little, so that visits do not form a pattern;
- pages are kept as evidence only when something changed;
- a website a person stopped is never started again by the app.

A check never changes the analysis or the human decision of a case. Pages open in the same locked browser as a capture: view only.
"""
import difflib
import json
import os
import random
import re
import shutil
import socket
import subprocess
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from . import config, intel, jobs, knowledge, outputs, profile, rules, store, tuning

ITEMS = [("status", "Website online or offline"), ("ip", "IP address"), ("dns", "DNS records (nameserver, mail, alias)"), ("hosting", "Hosting company"), ("registrar", "Registrar"), ("ssl", "SSL certificate"),
         ("content", "Website content"), ("gateway", "Payment gateway"), ("payid", "Payment identifiers (UPI, account, wallet)"), ("related", "New related domains"), ("blacklist", "Blacklist status"), ("expiry", "Domain or SSL about to expire")]
NAME = {"status": "Availability changed", "ip": "IP address changed", "dns": "DNS records changed", "hosting": "Hosting changed", "registrar": "Registrar changed", "ssl": "SSL certificate changed", "content": "Website content changed",
        "gateway": "Payment gateway changed", "payid": "Payment identifier changed", "related": "New related domain", "blacklist": "Blacklist status changed", "expiry": "Expiry is near"}
LEVEL = {"hosting": "High", "registrar": "High", "gateway": "High", "payid": "High", "blacklist": "High", "expiry": "Low"}
KEYS = [k for k, _ in ITEMS]
DEFAULT = ["status", "ip", "content", "payid"]
PAGE = {"status", "content", "gateway", "payid", "related"}
AGAIN = 15       # seconds between the two looks
OFFLINE = 300    # seconds until the next try when this computer has no internet
WARN_DAYS = (14, 7, 1)
_wake, _hold = threading.Event(), threading.Lock()
_now, _proc, _engine = {}, [], {"beat": 0.0, "thread": None}


class Stopped(Exception):
    pass


def utc(seconds=0):
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat(timespec="seconds")


# ---- the list ----

def clean(items):
    out = [k for k in KEYS if k in (items or [])]
    if not out:
        raise ValueError("Tick at least one thing to monitor.")
    return out


def hours_of(v):
    try:
        n = int(v)
    except (TypeError, ValueError):
        n = 0
    if not 1 <= n <= 720:
        raise ValueError("The monitoring interval must be 1 to 720 hours.")
    return n


def add(site_ids, items, hours, who):
    """Put websites on the list and start them. One address is listed once, whatever number of cases name it."""
    items, hours, new, old = clean(items), hours_of(hours), [], []
    for i in dict.fromkeys(site_ids):
        s = store.one("SELECT * FROM sites WHERE id=?", i)
        if not s:
            raise KeyError("Not found")
        with store.LOCK:
            w = store.one("SELECT id FROM watches WHERE url=?", s["url"])
            if w:
                old.append(w["id"])
                continue
            title = (json.loads(s["profile"]).get("capture") or {}).get("title") or s["host"]
            new.append(store.run("INSERT INTO watches(site_id,case_id,url,name,items,hours,state,who,added) VALUES(?,?,?,?,?,?,?,?,?)", s["id"], s["case_id"], s["url"], title[:120], json.dumps(items), hours, "stopped", who, store.now()))
        store.audit(s["case_id"], who, "monitoring_added", {"url": s["url"], "items": items, "hours": hours})
    res = start(new, who) if new else {"done": [], "failed": []}
    return {"added": new, "already": old, **res}


def pick(ids):
    rows = store.rows("SELECT * FROM watches ORDER BY id")
    if ids is None:
        return rows
    ids = {int(i) for i in ids}
    rows = [w for w in rows if w["id"] in ids]
    if len(rows) != len(ids):
        raise KeyError("Not found")
    return rows


def _until(ok, seconds):
    end = time.time() + seconds
    while True:
        if ok():
            return True
        if time.time() > end:
            return False
        time.sleep(.2)


def is_started(i):
    """Read back from the database and the engine, not from what was asked for."""
    w = store.one("SELECT state,next_check FROM watches WHERE id=?", i)
    return bool(w and w["state"] == "started" and w["next_check"] and engine_ok())


def is_stopped(i):
    w = store.one("SELECT state,next_check FROM watches WHERE id=?", i)
    return bool((not w or w["state"] == "stopped" and not w["next_check"]) and _now.get("id") != i)


def start(ids, who):
    ws = pick(ids)
    ensure()
    for w in ws:
        with store.LOCK:
            fresh = store.one("SELECT state FROM watches WHERE id=?", w["id"])
            if fresh["state"] == "started":
                continue
            store.run("UPDATE watches SET state='started', gen=gen+1, next_check=?, problem=NULL, changed_by=? WHERE id=?", store.now(), who, w["id"])
    beat = _engine["beat"]
    _wake.set()
    _until(lambda: _now or _engine["beat"] != beat, 10)  # the engine must show a sign of life after the request
    return _result(ws, is_started, who, "monitoring_started", 5)


def stop(ids, who):
    ws = pick(ids)
    with store.LOCK:
        for w in ws:
            store.run("UPDATE watches SET state='stopped', gen=gen+1, next_check=NULL, changed_by=? WHERE id=?", who, w["id"])
    if _now.get("id") in {w["id"] for w in ws}:
        _kill()
    return _result(ws, is_stopped, who, "monitoring_stopped", 60)


def _result(ws, test, who, action, seconds):
    _until(lambda: all(test(w["id"]) for w in ws), seconds)
    good = [w for w in ws if test(w["id"])]
    for w in good:
        store.audit(w["case_id"], who, action, {"url": w["url"], "verified": True})
    return {"done": [w["id"] for w in good], "failed": [w["url"] for w in ws if w not in good]}


def remove(i, who):
    r = stop([i], who)
    if r["failed"]:
        raise RuntimeError("It could not be confirmed that monitoring stopped, so the website stays on the list.")
    w = pick([i])[0]
    store.run("DELETE FROM watches WHERE id=?", w["id"])
    store.audit(w["case_id"], who, "monitoring_removed", {"url": w["url"]})


def check_now(i):
    with store.LOCK:
        w = pick([i])[0]
        if w["state"] != "started":
            raise ValueError("Start monitoring first.")
        store.update("watches", w["id"], next_check=store.now())
    _wake.set()


def settings(i, items, hours, who):
    items, hours = clean(items), hours_of(hours)
    with store.LOCK:
        w = pick([i])[0]
        nxt = min(w["next_check"], utc(hours * 3600)) if w["next_check"] else None
        if set(items) - set(json.loads(w["items"])) and nxt:
            nxt = store.now()  # a newly ticked item needs its first state now
        base = {k: v for k, v in json.loads(w["baseline"] or "{}").items() if k in items or k[0] == "_"}  # an item that is ticked again later starts fresh
        store.run("UPDATE watches SET items=?, hours=?, next_check=?, baseline=?, gen=gen+1 WHERE id=?", json.dumps(items), hours, nxt, json.dumps(base, ensure_ascii=False) if base else None, w["id"])
    if _now.get("id") == w["id"]:
        _kill()  # the running check used the old choice
    store.audit(w["case_id"], who, "monitoring_settings", {"url": w["url"], "items": items, "hours": hours})
    _wake.set()


def public(w):
    """One row for the screen. The state is what is really running."""
    state = "Started" if w["state"] == "started" and is_started(w["id"]) else "Not running" if w["state"] == "started" else "Stopped" if is_stopped(w["id"]) else "Stopping"
    n = store.one("SELECT COUNT(*) AS n, MAX(time) AS t, SUM(seen IS NULL) AS new FROM alerts WHERE site_id=?", w["site_id"])
    return {**{k: w[k] for k in ("id", "site_id", "case_id", "url", "name", "hours", "added", "last_check", "next_check", "problem")}, "items": json.loads(w["items"]), "state": state, "changes": n["n"], "new": n["new"] or 0, "last_change": n["t"]}


# ---- engine ----

def ensure():
    if not (_engine["thread"] and _engine["thread"].is_alive()):
        _engine["thread"] = threading.Thread(target=_loop, daemon=True)
        _engine["beat"] = time.time()
        _engine["thread"].start()


def engine_ok():
    t = _engine["thread"]
    return bool(t and t.is_alive() and time.time() - _engine["beat"] < 900)


def _loop():
    while True:
        try:
            _engine["beat"] = time.time()
            with store.LOCK:
                w = store.one("SELECT * FROM watches WHERE state='started' AND next_check<=? ORDER BY next_check, id LIMIT 1", store.now())
                if w:
                    _now.update(id=w["id"], gen=w["gen"])
            if not w:
                _wake.wait(2)
                _wake.clear()
                continue
            try:
                check(w)
            except Stopped:
                pass
            except Exception as e:
                later(w, 900, "The last check failed: " + (str(e) or type(e).__name__)[:250])
                print("monitor:", repr(e), flush=True) if not isinstance(e, (RuntimeError, ValueError, TimeoutError)) else None
        except Exception as e:
            print("monitor:", repr(e), flush=True)
            time.sleep(2)
        finally:
            _now.clear()


def halted():
    _engine["beat"] = time.time()
    w = store.one("SELECT state,gen FROM watches WHERE id=?", _now.get("id"))
    return not w or w["state"] != "started" or w["gen"] != _now.get("gen")


def alive():
    if halted():
        raise Stopped


def later(w, seconds, problem=None, **more):
    """Write only while this check is still the wanted one."""
    more = {k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for k, v in more.items()}
    with store.LOCK:
        if not halted():
            store.update("watches", w["id"], next_check=utc(seconds), problem=problem, **more)


def _kill():
    with _hold:
        for p in _proc:
            jobs._kill(p)


def hold(p):
    with _hold:
        _proc[:] = [p]
    if halted():  # the stop came while the process was starting
        jobs._kill(p)


def worker(module, args, stdin=None, timeout=150):
    """Like pipeline.worker_json, but Stop can end it at once."""
    out = config.DATA / "tmp" / (uuid.uuid4().hex + ".json")
    flags = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    p = subprocess.Popen([config.worker_python(), "-m", "app.workers." + module, *map(str, args), str(out)], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", cwd=config.ROOT, env=config.worker_env(), **flags)
    hold(p)
    try:
        try:
            p.communicate(stdin or "", timeout=timeout)
        except subprocess.TimeoutExpired:
            raise RuntimeError("A lookup took longer than %d seconds." % timeout)
        finally:
            jobs._kill(p)
            p.wait(10)
        alive()
        res = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {"ok": False, "error": "A lookup stopped unexpectedly."}
    finally:
        out.unlink(missing_ok=True)
    if not res["ok"]:
        raise RuntimeError(res["error"])
    return res


# ---- one look at a website ----

def online():
    for ip in ("1.1.1.1", "8.8.8.8", "9.9.9.9"):
        try:
            socket.create_connection((ip, 443), 4).close()
            return True
        except OSError:
            pass
    return False


def domain_info(host, items, registrar=True):
    parts = {"dns"} if items & {"ip", "dns", "hosting", "ssl", "expiry", "related"} else set()
    parts |= {"hosting"} if "hosting" in items else set()
    parts |= {"registrar"} if registrar and items & {"registrar", "expiry"} else set()
    parts |= {"ssl"} if items & {"ssl", "expiry", "related"} else set()
    if not parts:
        return None
    if re.fullmatch(r"[\d.]+|.*:.*", host) or not rules.looks_like_domain(host):
        return None
    return profile.practice(host) or worker("domain", [host, ",".join(sorted(parts))])["info"]


def read_page(site, d):
    """The same reading as in an analysis, from a page folder that belongs to no case yet."""
    rec, read = json.loads((d / "capture.json").read_text(encoding="utf-8")), lambda n: (d / n).read_text(encoding="utf-8", errors="replace") if (d / n).exists() else ""
    ents = {}
    for line in read("text.txt").splitlines():
        for e in rules.extract(line, None)[0]:
            if e["confidence"] >= tuning.get()["limits"]["ident"] / 100:
                ents.setdefault((e["type"], e["value"]), {"type": e["type"], "value": e["value"], "tbl": "page text", "note": e.get("note") or ""})
    for c in rec["analysis"]["contacts"]:
        ents.setdefault((c["type"], c["value"]), {"type": c["type"], "value": c["value"], "tbl": "links", "note": "from a link"})
    hosts = {profile.host_of(r["url"]) for r in json.loads(read("requests.json") or "{}").get("requests", []) if r["url"].startswith("http")} - {""}
    imgs, tmp = profile.page_images(d), config.STAGING / uuid.uuid4().hex
    try:
        tmp.mkdir()
        qr = profile.read_codes(worker("qr", [], json.dumps({"images": imgs, "out": str(tmp)}), 120)["codes"]) if imgs else []
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return {"job": None, "rec": rec, "text": read("text.txt"), "ocr": "", "html": read("page.html.txt"), "hosts": hosts, "ents": list(ents.values()), "qr": qr}


def close(links):
    """Strangers share hosting: an IP address or nameserver alone is no reason for an alert about a related domain."""
    return any(l["strength"] == "strong" or l["strength"] == "medium" and l["relation"] != "Same IP address" for l in links)


def look(w, items, stage, registrar=True):
    """What the website looks like now. A value of None means it could not be read and is never compared."""
    site, cur, more = store.one("SELECT * FROM sites WHERE id=?", w["site_id"]), {}, {"time": store.now()}
    info = domain_info(site["host"], items, registrar)
    alive()
    if info:
        dns, errs, tls, reg = info.get("dns") or {}, " ".join(info.get("dns_errors") or []), info.get("tls") or {}, info.get("registration") or {}
        failed = lambda *ts: any(t + ": " in errs and "NoAnswer" not in errs for t in ts)
        ips = sorted(x["ip"] for x in info.get("ips", []))
        host = sorted({x.get("organisation") or x.get("as_name") or "" for x in info.get("ips", [])} - {""})
        cur.update(ip=None if not ips and failed("A") else ips, dns=None if failed("NS", "MX", "CNAME") else sorted("%s %s" % (t, v) for t in ("NS", "MX", "CNAME") for v in dns.get(t, [])), hosting=host or None, registrar=reg.get("registrar"),
                   ssl={"sha256": tls["sha256"], "issuer": tls.get("issuer"), "valid_to": tls.get("valid_to")} if tls.get("sha256") else None)
        cur["expiry"] = {k: v[:10] for k, v in (("SSL certificate", tls.get("valid_to")), ("Domain registration", reg.get("expires"))) if v} or None
        more.update(ips=ips, asn=sorted({x.get("asn") or "" for x in info.get("ips", [])} - {""}), hosting=host, nameservers=dns.get("NS", []), registrar=reg.get("registrar"), registered=(reg.get("created") or "")[:10], cert_issuer=tls.get("issuer"), cert_until=(tls.get("valid_to") or "")[:10], cert_sha256=tls.get("sha256"))
    if items & PAGE:
        _, scope = jobs.check_url(site["url"], "")
        for n in range(tuning.plan("monitor")[0] + 1):  # one bad moment is not reported as offline
            if n:
                tuning.pause("monitor", n)
                alive()
                shutil.rmtree(stage, ignore_errors=True)
            jobs.browse({"url": site["url"], "scope": scope, "out": str(stage), "route": random.choice(jobs.routes()), "demo_hosts": config.demo_hosts(), "timeout": jobs.PAGE_TIMEOUT, "quick": True}, hold, halted)
            alive()
            _, bad = jobs.receive(stage)
            if bad:
                raise RuntimeError("The page files did not match their hashes and were thrown away.")
            ev = read_page(site, stage)
            if not jobs.plans.again({"outcome": ev["rec"]["outcome"], "http_status": ev["rec"].get("http_status"), "detail": ev["rec"].get("detail")}, jobs.routes(), n + 1):
                break
        rec, seen = ev["rec"], ev["rec"]["outcome"] in profile.READABLE
        if rec["outcome"] == "route_failed":
            raise RuntimeError("The exit route is not working. Check it under Settings, AI model.")
        cur["status"] = "Online" if seen else rec["outcome"].replace("_", " ").capitalize()
        more.update(status=cur["status"], http_status=rec.get("http_status"), final_url=rec.get("final_url"), title=rec.get("title"), detail=rec.get("detail"))
        if not more.get("ips") and rec.get("server_ips"):
            more["ips"] = rec["server_ips"]
        if seen:
            pay = profile.payment(site, ev, profile.claimed_brands(site, ev))
            cur.update(content=ev["text"][:40000], gateway=sorted({g["domain"] or g["name"] for g in pay["gateways"]}), payid=sorted({"%s: %s" % ({"upi": "UPI", "crypto_wallet": "Wallet", "bank_account": "Account", "ifsc": "IFSC"}.get(i["type"], i["type"].replace("_", " ").capitalize()), i["value"]) for i in pay["ids"]}))
            more.update(gateways=cur["gateway"], payids=cur["payid"])
            if "related" in items:
                cur["related"] = sorted({r["domain"] for r in profile.relations(site, profile.keys(site, ev, info, pay))["related"] if close(r["links"])})
    if "blacklist" in items:
        a = intel.assess(site["case_id"], site["url"], site["host"], [c["id"] for c in profile.complaints_of(site["id"])], [])
        cur["blacklist"] = a["blacklist"] + (" (%s)" % ", ".join(dict.fromkeys(h["source"] for h in a["blacklist_hits"])) if a["blacklist_hits"] else "")
        more["blacklist"] = cur["blacklist"]
    return {k: cur.get(k) for k in items}, more


def no_numbers(t):
    return re.sub(r"\d+", "0", t)  # counters, clocks and dates are not a change of content


def lines(t):
    return [" ".join(x.split()) for x in t.splitlines() if x.strip()]


def compare(old, cur):
    """[(item, level, before, after, more)] for the significant differences."""
    out = []
    show = lambda v: (", ".join(v) or "None") if isinstance(v, list) else str(v)
    for k in KEYS:
        a, b = old.get(k), cur.get(k)
        if k not in old or a is None or b is None or a == b and k != "expiry":
            continue
        level, more = LEVEL.get(k, "Medium"), {}
        if k == "content":
            x, y = no_numbers(a), no_numbers(b)
            same = 1.0 if x == y else max(profile.alike(profile.sketch(x), profile.sketch(y)), difflib.SequenceMatcher(None, lines(x), lines(y), autojunk=False).ratio() if len(x) < 4000 else 0)
            if same >= .9:
                continue
            la, lb = lines(a), lines(b)
            more = {"text_added": " | ".join(t for t in lb if t not in la)[:1500], "text_removed": " | ".join(t for t in la if t not in lb)[:1500]}
            a, b = more["text_removed"][:300] or "Earlier text, nothing was removed", "%d%% of the text is the same. New: %s" % (same * 100, more["text_added"][:200] or "nothing, text was removed")
        elif k == "related":
            b = [x for x in b if x not in a]
            if not b:
                continue
            a = "%d known before" % len(a)
        elif k == "status":
            level = "High" if b == "Online" else "Medium"
        elif k == "ssl":
            renewed = a["issuer"] == b["issuer"]
            level = "Low" if renewed else "Medium"
            a, b = "%s, valid to %s" % (a["issuer"], (a["valid_to"] or "")[:10]), "%s, valid to %s%s" % (b["issuer"], (b["valid_to"] or "")[:10], " (same issuer, probably a renewal)" if renewed else "")
        elif k == "expiry":
            near = lambda d: next((n for n in sorted(WARN_DAYS) if (datetime.fromisoformat(d) - datetime.now()).days < n), None)
            soon = [t for t, d in b.items() if near(d) and (old.get("_warned") or {}).get(t) != [d, near(d)]]
            if not soon:
                continue
            more = {"_warned": {**(old.get("_warned") or {}), **{t: [b[t], near(b[t])] for t in soon}}}
            a, b = "Valid", "; ".join("%s ends on %s" % (t, b[t]) for t in soon)
        out.append((k, level, show(a)[:600], show(b)[:600], more))
    return out


def check(w):
    items = set(json.loads(w["items"]))
    site = store.one("SELECT * FROM sites WHERE id=?", w["site_id"])
    base, stage = json.loads(w["baseline"]) if w["baseline"] else None, config.STAGING / uuid.uuid4().hex
    demo = site["host"] in config.demo_hosts()
    pause = w["hours"] * 3600 * random.uniform(.95, 1.05)
    try:
        # The registry is asked at most once a day, however short the interval is.
        cur, more = look(w, items, stage, demo or not base or base.get("_reg", "") < utc(-82800))
        dead = cur.get("status", "Online") != "Online" or "ip" in cur and not cur["ip"]
        if not demo and (dead or not base) and not online():
            return later(w, OFFLINE, "This computer has no internet connection. It will be tried again in a few minutes.")
        if base is None:
            keep = {k: v for k, v in cur.items() if v is not None}
            keep["_reg"] = store.now()
            return later(w, pause, None, baseline=keep, first=more, state_now=more, last_check=store.now())
        found = compare(base, cur)
        if found:
            alive()
            if _pause(2 if demo else AGAIN):
                raise Stopped
            shutil.rmtree(stage, ignore_errors=True)
            cur, more = look(w, items | {"ip", "dns", "hosting", "registrar", "ssl"}, stage)  # full details for the record
            if not demo and cur.get("status", "Online") != "Online" and not online():
                return later(w, OFFLINE, "This computer has no internet connection. It will be tried again in a few minutes.")
            both = {k for k, *_ in found}
            found = [f for f in compare(base, {k: cur.get(k) for k in items}) if f[0] in both]
        # An address that keeps going back and forth (load balancing) is reported twice at most.
        turns = base.get("_turns") or {}
        keep = {**base, "_reg": store.now()} if more.get("registrar") else dict(base)
        for k in items:
            if keep.get(k) is None and cur.get(k) is not None:
                keep[k] = cur[k]
        with store.LOCK:
            alive()
            ids, told = [], []
            for k, level, a, b, extra in found:
                keep[k] = sorted(set(base[k]) | set(cur[k])) if k == "related" else cur[k]
                keep.update({x: v for x, v in extra.items() if x.startswith("_")})
                if k == "ip":
                    turns[b] = turns.get(b, 0) + 1
                    keep["_turns"] = dict(list(turns.items())[-60:])
                    if turns[b] > 2:
                        continue
                told.append(k)
                ids.append(store.run("INSERT INTO alerts(case_id,site_id,time,kind,level,old,new,detail) VALUES(?,?,?,?,?,?,?,?)", w["case_id"], w["site_id"], more["time"], NAME[k], level, a, b, json.dumps({**more, **{x: v for x, v in extra.items() if not x.startswith("_")}}, ensure_ascii=False)))
            later(w, pause, None, baseline=keep, state_now={**json.loads(w["state_now"] or "{}"), **{k: v for k, v in more.items() if v not in (None, "", [])}, "time": more["time"]}, last_check=store.now())
        for k in told:
            store.audit(w["case_id"], "system", "monitoring_change", {"url": w["url"], "change": NAME[k]})
        if ids and items & PAGE:
            evidence(w, site, stage, ids)
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def _pause(seconds):
    end = time.time() + seconds
    while time.time() < end:
        if halted():
            return True
        time.sleep(.5)
    return halted()


def evidence(w, site, stage, ids):
    """Keep the page that shows the change: hashed, sealed and stored in the case like any other capture."""
    try:
        jid = jobs.request(site["case_id"], site["url"], "Change found by live monitoring", "", w["who"])
    except ValueError:
        return  # this address is being captured by a case run at this moment
    store.update("jobs", jid, status="running", approved_by=w["who"])
    store.audit(site["case_id"], w["who"], "capture_approved", {"job": jid, "url": site["url"], "by": "live monitoring"})
    try:
        jobs._run(store.one("SELECT * FROM jobs WHERE id=?", jid), ready=stage)
    except Exception as e:
        store.update("jobs", jid, status="done", outcome="error", detail=str(e), finished=store.now())
        return
    d = store.case_dir(site["case_id"]) / "captures" / (store.one("SELECT folder FROM jobs WHERE id=?", jid)["folder"] or "none") / "screenshot.png"
    for i in ids:
        a = json.loads(store.one("SELECT detail FROM alerts WHERE id=?", i)["detail"])
        a.update(capture=jid, screenshot_sha256=store.sha256_file(d) if d.exists() else None)
        store.update("alerts", i, detail=a)


# ---- view and export ----

FULL = [("Case", None), ("Complaint", None), ("Website status", "status"), ("HTTP status", "http_status"), ("Final URL", "final_url"), ("Page title", "title"), ("IP address", "ips"), ("Hosting", "hosting"), ("ASN", "asn"), ("Nameservers", "nameservers"), ("Registrar", "registrar"), ("Registered on", "registered"),
        ("SSL issuer", "cert_issuer"), ("SSL valid to", "cert_until"), ("SSL SHA-256", "cert_sha256"), ("Payment gateway", "gateways"), ("Payment identifiers", "payids"), ("Blacklist", "blacklist"), ("Text added", "text_added"), ("Text removed", "text_removed"), ("Capture number", "capture"), ("Screenshot SHA-256", "screenshot_sha256"), ("Seen by", None), ("Time (UTC)", None)]


def table(ids=None, full=True):
    """(head, rows): the first state and every change of the chosen websites, oldest first."""
    head, rows = ["Time", "Website", "URL", "Change", "Level", "Before", "After"] + ([h for h, _ in FULL] if full else []), []
    for w in pick(ids):
        title = store.one("SELECT title FROM cases WHERE id=?", w["case_id"])["title"]
        refs = ", ".join(c["ref"] for c in profile.complaints_of(w["site_id"])) or "None"
        ev = [{"time": json.loads(w["first"])["time"], "kind": "First state", "level": "", "old": "", "new": "Monitoring began", "seen": "", "detail": w["first"]}] if w["first"] else []
        for a in ev + store.rows("SELECT * FROM alerts WHERE site_id=? ORDER BY id", w["site_id"]):
            d = json.loads(a["detail"] or "{}")
            text = lambda v: ", ".join(map(str, v)) if isinstance(v, list) else "" if v is None else v
            fixed = {"Case": title, "Complaint": refs, "Seen by": a["seen"] or "", "Time (UTC)": a["time"]}
            rows.append([outputs.local(a["time"]), w["name"], w["url"], a["kind"], a["level"], a["old"], a["new"]] + ([fixed[h] if k is None else text(d.get(k)) for h, k in FULL] if full else []))
    return head, rows


def full_details():
    return store.get_setting("monitor_full", True)
