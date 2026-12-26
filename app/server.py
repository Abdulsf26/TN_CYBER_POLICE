"""HTTP API and static files. Standard library only."""
import csv
import gzip
import hashlib
import io
import json
import mimetypes
import os
import re
import shutil
import sys
import threading
import traceback
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlsplit

from . import ai_setup, families, auth, clone, config, correlate, discover, graph, infra, intake, intel, jobs, knowledge, learning, linkdb, live, llm, monitor, notices, outputs, pipeline, plans, portal, profile, refs, runs, scan, scoring, setup_env, fullsite, store, validate, tuning

ROUTES = []
JSON_COLS = ("steps", "checks", "copies", "validation", "stats", "attempts", "scope", "options", "outputs", "profile", "fields")


def api(method, rx, role=None):
    """Reading needs any signed-in user, changing needs an analyst; role overrides that ('open' needs no sign-in)."""
    def deco(fn):
        ROUTES.append((method, re.compile("/api/" + rx + r"\Z"), fn, role or ("viewer" if method == "GET" else "analyst")))
        return fn
    return deco


def unpack(r):
    return {k: json.loads(v) if k in JSON_COLS and v else v for k, v in r.items()}


def need(sql, *a):
    r = store.one(sql, *a)
    if not r:
        raise KeyError("Not found")
    return unpack(r)


@api("GET", "hello", "open")
def hello(h):
    """What the sign-in page needs to know."""
    practice = [{"name": n, "role": r, "password": auth.DEMO_PASSWORD} for n, r in auth.DEMO.items()]
    return {"app": "cyber-patrol", "temporary": False, "first_run": auth.first_run(), "demo": bool(config.demo_hosts()), "practice": practice if config.demo_hosts() and store.get_setting("demo_accounts") else []}


@api("POST", "login", "open")
def login(h):
    b = h.body()
    return auth.login(b.get("name"), b.get("password"), h.client_address[0])


@api("POST", "password", "viewer")
def password(h):
    b = h.body()
    auth.change(h.user["name"], b.get("old"), b.get("new"), h.headers.get("X-Token"))
    return {"ok": True}


@api("GET", "files")
def files(h):
    """Every imported file of every case, the newest first."""
    out = store.rows("SELECT s.*, c.title AS case_title FROM sources s JOIN cases c ON c.id=s.case_id WHERE s.kind<>'capture' ORDER BY s.created DESC, s.id DESC LIMIT 1000")
    for s in out:
        for k in ("steps", "stats"):
            s[k] = json.loads(s[k]) if isinstance(s[k], str) else s[k]
        for k in ("path", "checks", "validation"):
            s.pop(k, None)
    return out


@api("POST", "first-admin", "open")
def first_admin(h):
    b = h.body()
    with store.LOCK:
        if not auth.first_run():
            raise ValueError("An administrator already exists. Sign in.")
        auth.add(b.get("name"), b.get("password"), "admin", b.get("email"))
    return auth.login(b["name"], b["password"])


@api("POST", "logout", "viewer")
def logout(h):
    fullsite.drop(h.user["name"])
    auth.logout(h.headers.get("X-Token"))
    return {"ok": True}


@api("GET", "users", "admin")
def users(h):
    return store.rows("SELECT id,name,email,role,title,active,created FROM users ORDER BY name")


@api("POST", "users", "admin")
def add_user(h):
    b = h.body()
    if b.get("informed") is not True:
        raise ValueError("Confirm that the user was informed.")
    auth.add(b.get("name"), b.get("password"), b.get("role"), b.get("email"), b.get("title"))
    return {"ok": True}


@api("POST", r"users/(\d+)/(enable|disable)", "admin")
def switch_user(h, uid, what):
    auth.set_active(int(uid), what == "enable")
    return {"ok": True}


@api("GET", "status")
def status(h):
    return {"user": {"name": h.user["name"], "role": h.user["role"], "title": (store.one("SELECT title FROM users WHERE name=?", h.user["name"]) or {}).get("title") or "", "temporary": False}, "alerts": store.one("SELECT COUNT(*) AS n FROM alerts WHERE seen IS NULL")["n"], "linked": store.one("SELECT COUNT(*) AS n FROM gmatch WHERE seen=''")["n"], "flagged": notices.waiting(), "mirrors": families.fresh(), "notice": {"formats": notices.FORMATS, "fields": notices.OFFICER, "officer": store.get_setting("notice_officer", {})}, "stages": runs.STAGES, "watch": {"items": monitor.ITEMS, "defaults": monitor.DEFAULT, "full": monitor.full_details()}, "outputs": runs.OUTPUTS, "rules": {"id": knowledge.get()["id"], "version": knowledge.get()["version"]}, "ready": setup_env.ready(), "model": llm.get(), "routes": [r if r == "direct" else r.split("://")[0] + "://" + r.split("@")[-1].split("//")[-1] for r in jobs.routes()],
            "demo": bool(config.demo_hosts()), "setup": setup_env.STATE,
            "templates": {k: {"label": v["label"], "columns": list(v["columns"])} for k, v in validate.TEMPLATES.items()}}


@api("POST", "setup", "admin")
def setup(h):
    setup_env.start()
    return setup_env.STATE


@api("GET", "cases")
def cases(h):
    return store.rows("""SELECT c.*, (SELECT COUNT(*) FROM sources s WHERE s.case_id=c.id) AS sources,
        (SELECT COUNT(*) FROM entities e WHERE e.case_id=c.id) AS entities, (SELECT COUNT(*) FROM jobs j WHERE j.case_id=c.id AND j.status='awaiting') AS awaiting,
        (SELECT COUNT(*) FROM complaints m WHERE m.case_id=c.id) AS complaints, (SELECT COUNT(*) FROM sites t WHERE t.case_id=c.id) AS sites
        FROM cases c ORDER BY created DESC, rowid DESC""")


@api("POST", "cases")
def new_case(h):
    b = h.body()
    return {"id": store.create_case(b.get("title", ""), h.user["name"], b.get("purpose", ""))}


@api("POST", "demo")
def demo(h):
    if not config.demo_hosts():
        raise ValueError("Start the app with --demo to use the sample case.")
    from demo import seed
    if h.body().get("kind") == "lists":
        return seed.blacklist()
    return {"id": seed.daily(h.user["name"]) if h.body().get("kind") == "ncrp" else seed.load()}


@api("POST", "demo/change")
def demo_change(h):
    if not config.demo_hosts():
        raise ValueError("Start the app with --demo to use the practice websites.")
    from demo import site
    site.CHANGED = not site.CHANGED
    return {"changed": site.CHANGED}


@api("GET", r"cases/([\w-]+)")
def case(h, cid):
    c = need("SELECT * FROM cases WHERE id=?", cid)
    c["sources"] = [unpack(r) for r in store.rows("SELECT id,name,kind,folder,sha256,size,status,template,mode,steps,stats,sealed,created FROM sources WHERE case_id=? ORDER BY id DESC", cid)]
    c["jobs"] = [unpack(r) for r in store.rows("SELECT * FROM jobs WHERE case_id=? ORDER BY id DESC", cid)]
    c["types"] = store.rows("SELECT type, COUNT(*) AS n, COUNT(DISTINCT value) AS u FROM entities WHERE case_id=? GROUP BY type ORDER BY u DESC", cid)
    c["remarks"] = store.one("SELECT COUNT(*) AS n FROM remarks WHERE case_id=?", cid)["n"]
    c["folders"] = config.IMPORT_FOLDERS + store.extra_folders(cid)
    c["path"] = str(store.case_dir(cid))
    return c


@api("POST", r"cases/([\w-]+)/folders")
def folder(h, cid):
    store.add_folder(cid, h.body().get("name", ""))
    return {"ok": True}


@api("PUT", r"cases/([\w-]+)/import")
def upload(h, cid):
    q = h.query
    args = (q.get("folder", "data"), q.get("template", "any"), q.get("mode", "rules"))
    pipeline.check_request(cid, *args)
    staged = h.receive_file()
    return {"id": pipeline.import_file(cid, q.get("name", ""), staged, *args, custom=[c for c in q.get("columns", "").split(",") if c.strip()])}


@api("POST", r"cases/([\w-]+)/db/tables")
def db_tables(h, cid):
    store.case_dir(cid)
    return {"tables": pipeline.worker_json("dbpull", stdin=json.dumps({**h.body(), "table": None}), timeout=60)["tables"]}


@api("POST", r"cases/([\w-]+)/db/import")
def db_import(h, cid):
    b = h.body()
    if not b.get("table"):
        raise ValueError("Choose a table.")
    return {"id": pipeline.import_db(cid, b, b.get("template", "any"), b.get("mode", "rules"), [c for c in (b.get("columns") or "").split(",") if c.strip()])}


@api("GET", r"sources/(\d+)")
def source(h, sid):
    s = need("SELECT * FROM sources WHERE id=?", sid)
    s["entities"] = store.rows("SELECT tbl,row,col,type,value,raw,origin,confidence,note FROM entities WHERE source_id=? ORDER BY id LIMIT 500", sid)
    s["remarks"] = store.rows("SELECT tbl,row,col,text,status,remark FROM remarks WHERE source_id=? ORDER BY id LIMIT 300", sid)
    return s


@api("GET", r"cases/([\w-]+)/entities")
def entities(h, cid):
    q, sql, a = h.query, "WHERE e.case_id=?", [cid]
    if q.get("type"):
        sql, a = sql + " AND e.type=?", a + [q["type"]]
    if q.get("q"):
        sql, a = sql + " AND (instr(lower(e.value), lower(?)) OR instr(lower(e.raw), lower(?)))", a + [q["q"], q["q"]]
    base = "FROM entities e JOIN sources s ON s.id=e.source_id " + sql
    return {"total": store.one("SELECT COUNT(*) AS n FROM (SELECT 1 %s GROUP BY e.type, e.value)" % base, *a)["n"], "rows": store.rows(
        """SELECT e.type, e.value, COUNT(*) AS n, COUNT(DISTINCT e.source_id) AS sources, GROUP_CONCAT(DISTINCT s.name) AS names, MIN(e.origin) AS origin,
        MAX(e.confidence) AS confidence, MAX(e.note) AS note %s GROUP BY e.type, e.value ORDER BY sources DESC, n DESC, e.value LIMIT 200 OFFSET ?""" % base, *a, max(0, int(q.get("offset", 0))))}


@api("GET", r"cases/([\w-]+)/remarks")
def remarks(h, cid):
    return store.rows("SELECT r.*, s.name AS source FROM remarks r JOIN sources s ON s.id=r.source_id WHERE r.case_id=? ORDER BY r.id LIMIT 500", cid)


@api("GET", "graph/status")
def graph_status(h):
    return graph.status()


@api("GET", "families")
def families_get(h):
    return families.get()


@api("GET", r"families/([a-z0-9.-]{3,253})/next")
def families_next(h, key):
    if h.user["role"] != "viewer":
        families.seen(key)
    return families.following(key)


@api("POST", r"families/([a-z0-9.-]{3,253})/(check|watch)")
def families_do(h, key, what):
    b = h.body()
    if what == "check":
        return families.check(families.family(key)["key"], h.user["name"])
    families.watch(key, b.get("on") is True, h.user["name"])
    return {"ok": True}


@api("GET", "graph/groups")
def graph_groups(h):
    return graph.groups()


@api("GET", "graph/matches")
def graph_matches(h):
    return graph.matches()


@api("GET", "graph/search")
def graph_search(h):
    return graph.search(h.query.get("q", ""))


@api("GET", "graph/picture")
def graph_picture(h):
    n = lambda k: int(h.query[k]) if str(h.query.get(k, "")).isdigit() else None
    return graph.picture(n("grp"), n("node"), h.query.get("case"))


@api("GET", "graph/way")
def graph_way(h):
    return graph.way(int(h.query.get("a", "0")), int(h.query.get("b", "0")))


@api("GET", r"graph/point/(\d+)")
def graph_point(h, i):
    return graph.details(int(i))


@api("GET", r"graph/complaint/(\d+)")
def graph_complaint(h, i):
    return graph.of_complaint(int(i))


@api("POST", r"graph/point/(\d+)/aside")
def graph_aside(h, i):
    graph.aside(int(i), bool(h.body().get("on")))
    return {"ok": True}


@api("POST", "graph/rebuild", "admin")
def graph_rebuild(h):
    h.body()
    threading.Thread(target=graph.rebuild, daemon=True).start()
    return {"ok": True}


@api("GET", r"cases/([\w-]+)/links")
def links(h, cid):
    return correlate.links(cid)


@api("GET", r"cases/([\w-]+)/audit")
def audit(h, cid):
    e, broken = store.read_audit(cid)
    return {"entries": e[::-1][:300], "total": len(e), "broken_at": broken}


@api("POST", r"cases/([\w-]+)/verify")
def verify(h, cid):
    return pipeline.verify_case(cid)


@api("GET", r"cases/([\w-]+)/export\.(json|csv)")
def export(h, cid, kind):
    c = need("SELECT * FROM cases WHERE id=?", cid)
    rows = store.rows("""SELECT e.type, e.value, e.raw AS as_written, s.name AS source, s.sha256 AS source_sha256, e.tbl AS "table", e.row, e.col AS "column",
        e.origin AS found_by, e.confidence, e.note FROM entities e JOIN sources s ON s.id=e.source_id WHERE e.case_id=? ORDER BY e.id""", cid)
    if kind == "json":
        data = json.dumps({"case": c, "exported_at": store.now(), "sources": [unpack(r) for r in store.rows(
            "SELECT id,name,kind,sha256,size,status,template,mode,checks,validation,stats,created FROM sources WHERE case_id=?", cid)], "identifiers": rows,
            "remarks": store.rows("SELECT source_id,tbl,row,col,text,status,remark FROM remarks WHERE case_id=?", cid),
            "captures": [unpack(r) for r in store.rows("SELECT * FROM jobs WHERE case_id=?", cid)], "links": correlate.links(cid)}, ensure_ascii=False, indent=1).encode()
    else:
        f = io.StringIO()
        w = csv.writer(f)
        w.writerow(rows[0] if rows else ["type", "value"])
        for r in rows:  # a leading = + - @ would run as a formula in Excel
            w.writerow(["'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" else v for v in r.values()])
        data = f.getvalue().encode("utf-8-sig")
    store.audit(cid, None, "case_exported", {"format": kind, "sha256": hashlib.sha256(data).hexdigest()})
    return h.send(data, "application/json" if kind == "json" else "text/csv; charset=utf-8", name="%s.%s" % (cid, kind))


@api("POST", r"cases/([\w-]+)/captures")
def request_capture(h, cid):
    b, done, errors = h.body(), [], []
    store.case_dir(cid)
    for u in [x for x in re.split(r"\s+", b.get("urls", "")) if x][:50]:
        try:
            done.append(jobs.request(cid, u, b.get("purpose"), b.get("scope"), h.user["name"], b.get("pages"), b.get("speed") == "quick"))
        except ValueError as e:
            errors.append("%s: %s" % (u[:80], e))
    if not done and not errors:
        raise ValueError("Enter at least one address.")
    return {"requested": done, "errors": errors}


@api("GET", r"cases/([\w-]+)/found-urls")
def found_urls(h, cid):
    return store.rows("""SELECT e.value AS url, GROUP_CONCAT(DISTINCT s.name) AS names FROM entities e JOIN sources s ON s.id=e.source_id WHERE e.case_id=? AND e.type='url'
        AND e.value LIKE 'http%' AND s.kind<>'capture' AND e.value NOT IN (SELECT url FROM jobs WHERE case_id=?) GROUP BY e.value LIMIT 100""", cid, cid)


@api("POST", r"captures/(\d+)/(approve|reject)")
def decide(h, jid, what):
    h.body()
    jobs.decide(int(jid), what == "approve", h.user["name"])
    return {"ok": True}


@api("POST", r"captures/(\d+)/window")
def capture_window(h, jid):
    h.body()
    return {"id": jobs.window(int(jid), h.user["name"])}


def capture_dir(jid):
    j = need("SELECT * FROM jobs WHERE id=?", jid)
    if not j["folder"]:
        raise KeyError("Nothing was saved for this capture")
    return j, store.case_dir(j["case_id"]) / "captures" / j["folder"]


@api("GET", r"captures/(\d+)")
def capture(h, jid):
    j = need("SELECT * FROM jobs WHERE id=?", jid)
    if j["folder"]:
        _, d = capture_dir(jid)
        j["record"] = json.loads((d / "capture.json").read_text(encoding="utf-8"))
        j["text"] = (d / "text.txt").read_text(encoding="utf-8")[:20000] if (d / "text.txt").exists() else ""
        up = d.parent
        j["advice"] = plans.advice(j["outcome"])
        j["copies"] = [{**c, "sha256": store.sha256_file(up / c["folder"] / "screenshot.png")} if c.get("folder") and (up / c["folder"] / "screenshot.png").exists() else c for c in j["copies"] or []]
        j["clone"] = (d / "clone.json").exists() or (d / "page.html.txt").exists()
        j["files"] = [{"name": p.relative_to(d).as_posix(), "size": p.stat().st_size, "sha256": store.sha256_file(p)} for p in sorted(d.rglob("*")) if p.is_file()]
        store.audit(j["case_id"], None, "capture_viewed", {"job": int(jid)})
    return j


@api("GET", "latest")
def latest(h):
    """The websites checked last, each once, with the picture of its page."""
    out, seen, names = [], set(), {t["id"]: t["label"] for t in knowledge.get()["website_types"]}
    for r in store.rows("SELECT id,case_id,host,profile,analysed FROM sites WHERE analysed IS NOT NULL ORDER BY analysed DESC LIMIT 80"):
        p = json.loads(r["profile"] or "{}")
        cap = p.get("capture") or {}
        if r["host"] in seen or not p.get("score"):
            continue
        seen.add(r["host"])
        shot = cap.get("job") if cap.get("outcome") in ("ok", "partial") else None
        out.append({"id": r["id"], "case_id": r["case_id"], "host": r["host"], "analysed": r["analysed"], "level": p["score"].get("level"), "score": p["score"].get("percent"), "type": names.get((p.get("classification") or {}).get("type"), ""), "job": shot})
    return sorted(out[:24], key=lambda x: x["job"] is None)[:8]


@api("POST", r"captures/(\d+)/stop")
def capture_stop(h, i):
    h.body()
    jobs.stop(int(i), h.user["name"])
    return {"ok": True}


@api("GET", "runner")
def runner_list(h):
    """The websites that were opened in the isolated browser, the newest first."""
    return store.rows("SELECT j.id,j.case_id,j.url,j.status,j.outcome,j.pages,j.created,j.requested_by,j.folder,c.title AS case_title FROM jobs j JOIN cases c ON c.id=j.case_id WHERE j.purpose='Opened in the isolated browser' ORDER BY j.id DESC LIMIT 60")


@api("POST", "runner")
def runner_start(h):
    """Open a website in the locked browser on this computer: every page is photographed, every link is noted. The officer who asks also approves."""
    b, who = h.body(), h.user["name"]
    url = str(b.get("url") or "").strip()
    url, _ = jobs.check_url(url if re.match(r"(?i)https?://", url) else "https://" + url, "")
    cid = str(b.get("case") or "")
    if cid:
        need("SELECT id FROM cases WHERE id=?", cid)
    else:
        cid = store.create_case(urlsplit(url).hostname, who, "Opened in the isolated browser")
    jid = jobs.request(cid, url, "Opened in the isolated browser", b.get("scope"), who, b.get("pages") or 20, b.get("speed") == "quick")
    jobs.decide(jid, True, who)
    return {"case": cid, "job": jid}


@api("GET", r"captures/(\d+)/live")
def capture_live(h, i):
    j, after = need("SELECT * FROM jobs WHERE id=?", i), int(h.query.get("after") or 0)
    return {"events": [e for e in live.events("job:%d" % j["id"]) if e["n"] > after], "status": j["status"], "outcome": j["outcome"]}


@api("GET", r"captures/(\d+)/live/([0-9a-f]{64})")
def capture_live_picture(h, i, sha):
    return h.send(live.picture("job:%d" % int(i), sha), "image/png")


@api("GET", r"captures/(\d+)/older")
def capture_older(h, jid):
    """The picture of the archived copy, or its text."""
    j, d = capture_dir(jid)
    c = next((c for c in j["copies"] or [] if c.get("folder")), None)
    p = c and d.parent / c["folder"] / ("text.txt" if h.query.get("text") else "screenshot.png")
    if not p or not p.is_file():
        raise KeyError("Not found")
    return h.send(p.read_bytes(), "text/plain; charset=utf-8" if h.query.get("text") else "image/png")


@api("GET", r"captures/(\d+)/file")
def capture_file(h, jid):
    j, d = capture_dir(jid)
    p = (d / h.query.get("name", "")).resolve()
    if d.resolve() not in p.parents or not p.is_file():
        raise KeyError("Not found")
    if h.query.get("download"):
        store.audit(j["case_id"], None, "file_exported", {"job": int(jid), "file": p.name})
        return h.send(p.read_bytes(), "application/octet-stream", name=p.name)
    # Captured content is hostile: only images are shown, everything else is delivered as plain text.
    return h.send(p.read_bytes(), "image/png" if p.suffix == ".png" else "text/plain; charset=utf-8")


def copy_of(jid):
    j, d = capture_dir(jid)
    if not (d / "clone.json").exists() and not (d / "page.html.txt").exists():
        raise KeyError("No copy of this website was saved.")
    return j, clone.Copy(d)


@api("GET", r"captures/(\d+)/tree")
def capture_tree(h, jid):
    """The saved website as a tree of files, or the text of one of them."""
    j, c = copy_of(jid)
    t = h.query.get("path")
    if not t:
        return {**c.tree(), "case_id": j["case_id"]}
    if t not in c.files:
        raise KeyError("Not found")
    return h.send(c.read(t)[:400_000] if c.files[t]["kind"] != "screenshot" else b"", "text/plain; charset=utf-8")


@api("GET", r"captures/(\d+)/website\.zip")
def capture_zip(h, jid):
    j, c = copy_of(jid)
    p = config.DATA / "tmp" / (uuid.uuid4().hex + ".zip")
    try:
        clone.write_zip(c.d, p)
        store.audit(j["case_id"], None, "website_copy_exported", {"job": int(jid), "url": j["url"]})
        return h.send(p.read_bytes(), "application/zip", name=clone.folder_name(j) + ".zip")
    finally:
        p.unlink(missing_ok=True)


@api("POST", r"captures/(\d+)/site", "viewer")
def capture_site(h, jid):
    """Open the saved website itself, as the whole screen. See app/fullsite.py for what keeps it apart."""
    h.body()
    j, c = copy_of(jid)
    store.audit(j["case_id"], h.user["name"], "saved_website_opened", {"job": int(jid), "url": j["url"]})
    return fullsite.start(int(jid), c, h.user["name"])


@api("POST", r"sites-open/([\w-]+)/close", "viewer")
def site_close(h, token):
    h.body()
    return {"closed": fullsite.close(token, h.user["name"])}


@api("GET", "learning")
def learning_get(h):
    return learning.public()


@api("POST", "learning", "admin")
def learning_set(h):
    learning.save(h.body())
    return learning.public()


@api("POST", r"learning/(\d+)/(on|off)", "admin")
def learning_switch(h, i, what):
    learning.switch(int(i), what == "on")
    return learning.public()


@api("POST", "model", "admin")
def model(h):
    b = h.body()
    llm.save(b.get("mode"), b.get("url", ""), b.get("model", ""), b.get("key"))
    return llm.get()


@api("POST", "model/test", "admin")
def model_test(h):
    return llm.test(h.body().get("mode"))


@api("GET", "model/find")
def model_find(h):
    return llm.find()


@api("GET", "model/auto", "admin")
def model_auto(h):
    return ai_setup.public()


@api("POST", "model/auto", "admin")
def model_auto_start(h):
    ai_setup.start(h.body().get("model") or None)
    return ai_setup.public()


@api("POST", r"model/auto/(stop|remove)", "admin")
def model_auto_end(h, what):
    h.body()
    ai_setup.cancel() if what == "stop" else ai_setup.remove()
    return ai_setup.public()


@api("GET", "fallbacks")
def fallbacks(h):
    now = plans.switches()
    return {"switches": [{"id": k, "name": n, "help": t, "on": now[k]} for k, n, t in plans.SWITCHES],
            "plan": [{"id": k, "again": {"time": "Waits and asks again", "route": "Through another exit route", "wait": "Waits for the check to open"}.get(v[0], ""), "copy": v[1], "advice": v[2]} for k, v in plans.PLAN.items() if k != "interrupted"]}


@api("POST", "fallbacks", "admin")
def set_fallbacks(h):
    plans.save(h.body())
    return {"ok": True}


@api("POST", "routes", "admin")
def set_routes(h):
    old = {r.split("@")[-1]: r for r in jobs.routes() if "@" in r}
    items = [old.get(x.split("://", 1)[-1], x) if "@" not in x else x for x in h.body().get("routes", "").split()]  # keep passwords the page never shows
    jobs.save_routes(items)
    return {"ok": True}


# ---- complaints, websites, verification ----

@api("POST", r"cases/([\w-]+)/found")
def case_found(h, cid):
    """What the imported file holds: complaints, websites and identifiers, before anything is opened."""
    h.body()
    need("SELECT id FROM cases WHERE id=?", cid)
    profile.collect(cid)
    n = {r["type"]: r["n"] for r in store.rows("SELECT e.type, COUNT(DISTINCT e.value) AS n FROM entities e JOIN sources s ON s.id=e.source_id WHERE e.case_id=? AND s.kind<>'capture' GROUP BY e.type", cid)}
    return {"complaints": store.one("SELECT COUNT(*) AS n FROM complaints WHERE case_id=?", cid)["n"], "sites": len(profile.sites(cid)), "types": n}


@api("GET", r"cases/([\w-]+)/complaints")
def complaints(h, cid):
    return store.rows("""SELECT c.id,c.ref,c.date,c.category,c.narrative,
        (SELECT t.ticket FROM tickets t WHERE t.complaint_id=c.id ORDER BY t.id DESC LIMIT 1) AS ticket,
        (SELECT GROUP_CONCAT(s.host, ', ') FROM sites s JOIN site_complaints x ON x.site_id=s.id WHERE x.complaint_id=c.id) AS sites,
        (SELECT status FROM runs r WHERE r.complaint_id=c.id ORDER BY r.id DESC LIMIT 1) AS run FROM complaints c WHERE c.case_id=? ORDER BY c.id LIMIT 5000""", cid)


@api("GET", "complaints")
def all_complaints(h):
    """Every complaint of every case, the newest first, with its ticket when it came from the public page."""
    one = h.query.get("case", "")
    rows = store.rows("""SELECT c.id,c.case_id,c.ref,c.date,c.category,substr(c.narrative,1,300) AS narrative,k.title AS case_title,s.created,s.name AS file,
        (SELECT t.ticket FROM tickets t WHERE t.complaint_id=c.id ORDER BY t.id DESC LIMIT 1) AS ticket,
        (SELECT COUNT(*) FROM site_complaints x WHERE x.complaint_id=c.id) AS sites,(SELECT status FROM runs r WHERE r.complaint_id=c.id ORDER BY r.id DESC LIMIT 1) AS run,
        (SELECT COUNT(*) FROM site_complaints x JOIN sites w ON w.id=x.site_id WHERE x.complaint_id=c.id AND w.analysed IS NOT NULL) AS done
        FROM complaints c JOIN cases k ON k.id=c.case_id LEFT JOIN sources s ON s.id=c.source_id %s ORDER BY c.id DESC LIMIT 3000""" % ("WHERE c.case_id=?" if one else ""), *([one] if one else []))
    state = {t["complaint_id"]: t["progress"] for t in portal.tickets() if t["complaint_id"]}
    for r in rows:
        iso = intake.day(r["date"])
        r["date"] = iso if iso[:4].isdigit() and iso[4:5] == "-" else r["date"]
        r["progress"] = state[r["id"]] if r["id"] in state else 0 if not r["done"] else 3 if r["done"] >= r["sites"] else 1
    return {"rows": rows, "total": store.one("SELECT COUNT(*) AS n FROM complaints")["n"]}


@api("PUT", "complaints/file")
def complaints_file(h):
    return intake.daily(store.safe_name(h.query.get("name", "")), h.receive_file(), h.query.get("title"), h.user["name"])


@api("POST", "complaints/new")
def complaint_new(h):
    """One complaint entered by hand. Its websites are examined at once, like those of the public page."""
    r = intake.typed(h.body(), h.user["name"])
    profile.collect(r["case"])
    r["sites"] = len(profile.sites(r["case"], r["id"]))
    if r["sites"]:
        runs.create([(r["case"], r["id"])], {**{k: True for k, _ in runs.STAGES + runs.OUTPUTS}, "mode": "rules", "reuse": True}, h.user["name"])
    return r


@api("GET", r"complaints/(template|backup)\.(csv|xlsx)", "analyst")
def complaints_sheet(h, what, kind):
    if what == "backup":
        for r in store.rows("SELECT DISTINCT case_id FROM complaints"):
            store.audit(r["case_id"], h.user["name"], "complaints_exported", {"kind": kind})
    return h.send(getattr(intake, what)(kind), "application/octet-stream", name="COMPLAINTS_%s.%s" % ("TEMPLATE" if what == "template" else store.now()[:10], kind))


@api("POST", r"cases/([\w-]+)/title")
def case_title(h, cid):
    old, new = need("SELECT * FROM cases WHERE id=?", cid)["title"], str(h.body().get("title") or "").strip()[:200]
    if not new:
        raise ValueError("Enter a name.")
    store.update("cases", cid, title=new)
    store.audit(cid, h.user["name"], "case_renamed", {"from": old, "to": new})
    return {"title": new}


@api("GET", r"complaints/(\d+)")
def complaint(h, i):
    c = need("SELECT * FROM complaints WHERE id=?", i)
    c["ticket"] = (store.one("SELECT ticket FROM tickets WHERE complaint_id=? ORDER BY id DESC LIMIT 1", c["id"]) or {}).get("ticket")
    c["entities"] = store.rows("SELECT type,value,col,origin,confidence,note,role FROM entities WHERE source_id=? AND tbl=? AND row=? ORDER BY id", c["source_id"], c["tbl"], c["row"])
    c["sites"] = [brief(s) for s in profile.sites(c["case_id"], c["id"])]
    c["runs"] = [unpack(r) for r in store.rows("SELECT * FROM runs WHERE complaint_id=? ORDER BY id DESC LIMIT 20", i)]
    return c


def watch_of(url):
    w = store.one("SELECT * FROM watches WHERE url=?", url)
    return monitor.public(w) if w else None


def brief(s):
    p, v = json.loads(s["profile"]), profile.verified(s)
    return {"id": s["id"], "url": s["url"], "host": s["host"], "analysed": s["analysed"], "complaints": [c["ref"] for c in p.get("complaints", [])], "outcome": (p.get("capture") or {}).get("outcome"),
            "type": v["review"]["type_label"] if v["review"] and v["current"] else (p.get("classification") or {}).get("type_label"), "confidence": (p.get("classification") or {}).get("confidence"), "score": v["score"], "status": (p.get("intel") or {}).get("status"),
            "blacklist": (p.get("intel") or {}).get("blacklist"), "verification": v["state"], "action": p.get("action")}


@api("GET", r"cases/([\w-]+)/sites")
def case_sites(h, cid):
    d = {x["domain"] for x in store.rows("SELECT domain FROM sites WHERE case_id=?", cid)}
    return {"sites": [brief(s) for s in profile.sites(cid)], "clusters": [g for g in profile.clusters() if d & {x["domain"] for x in g["domains"]}]}


@api("GET", r"cases/([\w-]+)/sites\.(csv|xlsx)")
def export_sites(h, cid, kind):
    case, comp, comps, ss = outputs.gather(cid, None)
    if kind == "csv":
        data = outputs.csv_bytes(outputs.FIELDS, outputs.table_rows(ss, None))
    else:
        data = xlsx(outputs.sheets(case, None, comps, ss))
    store.audit(cid, None, "websites_exported", {"format": kind, "sha256": hashlib.sha256(data).hexdigest()})
    return h.send(data, "application/octet-stream", name="%s_websites.%s" % (cid, kind))


def xlsx(sheets):
    p = config.DATA / "tmp" / (uuid.uuid4().hex + ".xlsx")
    try:
        outputs.render({"op": "xlsx", "out": str(p), "sheets": sheets})
        return p.read_bytes()
    finally:
        p.unlink(missing_ok=True)


@api("GET", r"sites/(\d+)")
def site(h, i):
    s = need("SELECT * FROM sites WHERE id=?", i)
    s["profile"].pop("keys", None)
    (s["profile"].get("classification") or {}).pop("signs", None)
    s["verified"] = profile.verified(s)
    s["record"] = outputs.record(s) if s["analysed"] else []
    s["reviews"] = store.rows("SELECT time,who,decision,website_type,fraud_type,remarks,evidence,flags FROM reviews WHERE site_id=? ORDER BY id DESC", i)
    kn = knowledge.get()
    names = {part: {x["id"]: x["label"] for x in kn[part]} for part in ("website_types", "fraud_types", "flags")}
    for r in s["reviews"]:
        r["type_label"], r["fraud_label"] = names["website_types"].get(r["website_type"], r["website_type"]), names["fraud_types"].get(r["fraud_type"])
        r["flags_text"] = "; ".join("%s: %s" % (names["flags"].get(i, i), v) for i, v in json.loads(r.pop("flags") or "{}").items())
    s["alerts"] = store.rows("SELECT * FROM alerts WHERE site_id=? ORDER BY id DESC LIMIT 50", i)
    s["watch"] = watch_of(s["url"])
    cap = s["profile"].get("capture") or {}
    try:
        d = capture_dir(cap["job"])[1] if cap.get("job") else None
        s["copy"] = bool(d and ((d / "clone.json").exists() or (d / "page.html.txt").exists()))
    except (KeyError, OSError):
        s["copy"] = False
    k = knowledge.get()
    s["types"], s["frauds"], s["groups"] = [[t["id"], t["label"]] for t in k["website_types"]], [[t["id"], t["label"]] for t in k["fraud_types"]], knowledge.GROUPS
    s["notices"], s["flag"], s["to"] = notices.files(s), notices.state(s), notices.recipients({**s, "profile": json.dumps(s["profile"])})
    return s


@api("POST", r"sites/(\d+)/review")
def review(h, i):
    rid, taught = profile.review(int(i), h.body())
    return {"id": rid, "learned": taught}


@api("GET", "flagged")
def flagged(h):
    out = []
    for s in store.rows("SELECT s.*, c.title FROM sites s JOIN flagged f ON f.site_id=s.id JOIN cases c ON c.id=s.case_id ORDER BY f.added DESC, s.id"):
        cap = json.loads(s["profile"]).get("capture") or {}
        out.append({**brief(s), "case_id": s["case_id"], "case": s["title"], "shot": cap.get("job") if cap.get("screenshot_sha256") else None, "flag": notices.state(s), "notices": notices.files(s)})
    return out


@api("POST", r"sites/(\d+)/notice")
def notice(h, i):
    """Approval and final notice in one step."""
    return {"files": notices.approve(int(i), h.body(), h.user["name"])}


@api("POST", r"sites/(\d+)/notice/format")
def notice_format(h, i):
    """Format an officer's own finding with the connected local model."""
    return notices.format_finding(int(i), h.body().get("finding"), h.user["name"])


@api("POST", r"sites/(\d+)/(decline|reconsider)")
def notice_no(h, i, what):
    b = h.body()
    notices.decline(int(i), b.get("reason"), h.user["name"]) if what == "decline" else notices.reconsider(int(i), h.user["name"])
    return {"ok": True}


@api("GET", r"sites/(\d+)/(qr|notice)")
def site_file(h, i, what):
    s, name = need("SELECT * FROM sites WHERE id=?", i), h.query.get("name", "")
    d = store.case_dir(s["case_id"])
    if what == "qr" and re.fullmatch(r"qr_[0-9a-f]{12}\.png", name):
        p = d / "results" / ("site_%s" % i) / name
    elif what == "notice" and re.fullmatch(r"site_%s_[\w-]+\.(?:docx|pdf|txt|zip)" % i, name):
        p = d / "notices" / name
        store.audit(s["case_id"], None, "notice_downloaded", {"file": name})
    else:
        raise KeyError("Not found")
    if not p.is_file():
        raise KeyError("Not found")
    return h.send(p.read_bytes(), "image/png" if what == "qr" else "application/octet-stream", name=None if what == "qr" else name)


# ---- automation ----

@api("POST", "automate")
def automate(h):
    b = h.body()
    t = [(str(x.get("case")), x.get("complaint")) for x in b.get("targets", []) if isinstance(x, dict)][:200]
    if not t:
        raise ValueError("Tick at least one case.")
    return runs.create(t, b.get("options"), h.user["name"])


@api("PUT", "automate/file")
def automate_file(h):
    """A daily NCRP file becomes a new case and every ticked step runs on it."""
    try:
        opt = runs.clean(json.loads(h.query.get("options") or "{}"))
    except ValueError as e:
        raise ValueError("The options are not valid: %s" % e)
    r = intake.daily(store.safe_name(h.query.get("name", "")), h.receive_file(), h.query.get("title"), h.user["name"])
    return r if not r["new"] else {**r, **runs.create([(r["case"], None)], opt, h.user["name"])}


@api("GET", "runs")
def run_list(h):
    sql, a = "SELECT r.*, c.title, (SELECT ref FROM complaints m WHERE m.id=r.complaint_id) AS ref, (SELECT t.ticket FROM tickets t WHERE t.complaint_id=r.complaint_id ORDER BY t.id DESC LIMIT 1) AS ticket FROM runs r JOIN cases c ON c.id=r.case_id", []
    for k, col in (("batch", "r.batch"), ("case", "r.case_id"), ("complaint", "r.complaint_id")):
        if h.query.get(k):
            sql, a = sql + (" AND " if a else " WHERE ") + col + "=?", a + [h.query[k]]
    return [unpack(r) for r in store.rows(sql + " ORDER BY r.id DESC LIMIT 100", *a)]


@api("GET", r"runs/(\d+)/results")
def run_results(h, i):
    """The websites of a run as boxes: the same record as in the PDF and the text file, in its present state."""
    r = need("SELECT * FROM runs WHERE id=?", i)
    only = store.one("SELECT * FROM complaints WHERE id=?", r["complaint_id"]) if r["complaint_id"] else None
    out = []
    for s in profile.sites(r["case_id"], r["complaint_id"]):
        if not s["analysed"]:
            continue
        p, v, rec = json.loads(s["profile"]), profile.verified(s), outputs.record(s, only)
        cap, pay = p.get("capture") or {}, p.get("payment") or {}
        rej = {k for k, x in (v["review"]["flags"] if v["review"] and v["current"] else {}).items() if x == "rejected"}
        ips = (p.get("domain_info") or {}).get("ips", [])
        out.append({**brief(s), "case_id": s["case_id"], "record": rec, "shot": cap.get("job") if cap.get("screenshot_sha256") else None, "reason": cap.get("detail"), "benign": (p.get("classification") or {}).get("type") == "benign", "watch": watch_of(s["url"]), "flag": notices.state(s),
                    "flags": [f["label"] for f in sorted(p.get("flags", []), key=lambda f: -f["weight"]) if f["state"] == "hit" and f["id"] not in rej],
                    "ip": "; ".join("%s, %s" % (x["ip"], x.get("organisation") or x.get("as_name") or "owner unknown") for x in ips[:3]) or cap.get("ip") or "Not available",
                    "payment": ", ".join(pay.get("modes", [])[:4]) or "None seen"})
    order = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
    return {"sites": sorted(out, key=lambda s: (order.get((s["score"] or {}).get("level"), 4), -(s["score"] or {}).get("percent", 0)))}


@api("POST", r"runs/(\d+)/cancel")
def run_cancel(h, i):
    h.body()
    runs.cancel(int(i))
    return {"ok": True}


def a_run(i):
    r = store.one("SELECT * FROM runs WHERE id=?", i)
    if not r:
        raise KeyError("Not found")
    return r


@api("POST", r"runs/(\d+)/verify")
def run_verify(h, i):
    h.body()
    return outputs.verify(a_run(i))


@api("GET", r"runs/(\d+)/file")
def run_file(h, i):
    r, name = a_run(i), h.query.get("name", "")
    d = outputs.output_dir(r)
    if name not in [f["name"] for f in json.loads(r["outputs"])] + ["SHA256SUMS.txt", "SHA256SUMS.txt.sig", "signing.pub"] or not outputs.find(d, name).is_file():
        raise KeyError("Not found")
    store.audit(r["case_id"], None, "output_downloaded", {"run": int(i), "file": name})
    return h.send_path(outputs.find(d, name))


@api("GET", r"runs/(\d+)/live")
def run_live(h, i):
    """What happened in this run so far, step by step. After a restart of the app only the saved text is left."""
    r, after = need("SELECT * FROM runs WHERE id=?", i), int(h.query.get("after") or 0)
    key, saved = "run:" + i, store.case_dir(r["case_id"]) / "captures"
    ev = live.events(key)
    if not ev:
        f = store.case_dir(r["case_id"]) / "results" / ("run_%s_steps.json" % i)
        ev = [{k: v for k, v in e.items() if k != "sha256"} for e in json.loads(f.read_text(encoding="utf-8"))] if f.exists() else []
    elif r["status"] not in ("queued", "running"):
        available = {}
        for e in ev:
            sha = e.get("sha256")
            if not e.get("pic") or not isinstance(sha, str):
                continue
            if sha not in available:
                try:
                    live.picture(key, sha, saved)
                    available[sha] = True
                except KeyError:
                    available[sha] = False
            if not available[sha]:
                e.pop("pic", None)
                e.pop("sha256", None)
    return {"events": [e for e in ev if e["n"] > after], "status": r["status"]}


@api("GET", r"runs/(\d+)/live/([0-9a-f]{64})")
def run_live_picture(h, i, sha):
    r = need("SELECT case_id FROM runs WHERE id=?", i)
    saved = store.case_dir(r["case_id"]) / "captures"
    return h.send(live.picture("run:" + i, sha, saved), "image/png")


# ---- live monitoring ----

@api("GET", "monitor")
def monitor_list(h):
    return {"list": [monitor.public(w) for w in monitor.pick(None)], "alerts": store.rows("SELECT a.id,a.case_id,a.site_id,a.time,a.kind,a.level,a.old,a.new,a.seen,s.url,w.id AS watch FROM alerts a JOIN sites s ON s.id=a.site_id LEFT JOIN watches w ON w.site_id=a.site_id ORDER BY a.id DESC LIMIT 100")}


def id_list(v):
    if not isinstance(v, list) or not v or len(v) > 1000 or not all(isinstance(i, int) for i in v):
        raise ValueError("Choose at least one website.")
    return v


@api("POST", "monitor")
def monitor_add(h):
    b = h.body()
    return monitor.add(id_list(b.get("sites")), b.get("items"), b.get("hours"), h.user["name"])


@api("POST", "monitor/(start|stop)")
def monitor_switch(h, what):
    """ids null means every website. The answer is what was found afterwards, not what was asked for."""
    ids = h.body()["ids"]
    return (monitor.start if what == "start" else monitor.stop)(None if ids is None else id_list(ids), h.user["name"])


@api("POST", "monitor/options")
def monitor_options(h):
    store.set_setting("monitor_full", bool(h.body().get("full")))
    return {"ok": True}


@api("GET", r"monitor/export\.(csv|xlsx)")
def monitor_export(h, kind):
    head, rows = monitor.table([h.query["id"]] if h.query.get("id") else None, monitor.full_details())
    data = outputs.csv_bytes(head, rows) if kind == "csv" else xlsx([{"name": "Monitoring", "head": head, "rows": rows}])
    store.system_log("monitoring_exported", {"format": kind, "rows": len(rows), "sha256": hashlib.sha256(data).hexdigest()})
    return h.send(data, "application/octet-stream", name="monitoring." + kind)


@api("GET", r"monitor/(\d+)")
def monitor_one(h, i):
    w = monitor.pick([i])[0]
    al = store.rows("SELECT * FROM alerts WHERE site_id=? ORDER BY id DESC LIMIT 200", w["site_id"])
    return {**monitor.public(w), "first": json.loads(w["first"] or "null"), "now": json.loads(w["state_now"] or "null"), "alerts": [{**a, "detail": json.loads(a["detail"] or "{}")} for a in al], "details": monitor.FULL}


@api("POST", r"monitor/(\d+)/settings")
def monitor_settings(h, i):
    b = h.body()
    monitor.settings(int(i), b.get("items"), b.get("hours"), h.user["name"])
    return {"ok": True}


@api("POST", r"monitor/(\d+)/(check|remove)")
def monitor_do(h, i, what):
    h.body()
    monitor.check_now(int(i)) if what == "check" else monitor.remove(int(i), h.user["name"])
    return {"ok": True}


@api("POST", "alerts/seen")
def alerts_seen(h):
    i = h.body().get("id")
    store.run("UPDATE alerts SET seen=? WHERE seen IS NULL AND (? IS NULL OR id=?)", "%s, %s" % (h.user["name"], store.now()), i, i)
    return {"ok": True}


# ---- intelligence and rules ----

@api("GET", "intel")
def intel_list(h):
    q = h.query.get("q", "")
    return {"sources": store.rows("SELECT * FROM intel_sources ORDER BY id"), "total": store.one("SELECT COUNT(*) AS n FROM intel WHERE instr(value, lower(?))", q)["n"],
            "entries": store.rows("SELECT i.*, s.name AS source FROM intel i JOIN intel_sources s ON s.id=i.source_id WHERE instr(i.value, lower(?)) ORDER BY i.id DESC LIMIT 200", q), "types": sorted(intel.TYPES), "status": intel.STATUS}


@api("POST", "intel")
def intel_add(h):
    b = h.body()
    n = intel.add(intel.internal(), b.get("type"), b.get("value"), b.get("status"), category=b.get("category"), reason=b.get("reason"), date=store.now()[:10], action=b.get("action"), action_date=store.now()[:10] if b.get("action") else "", ref=b.get("ref"))
    if not n:
        raise ValueError("This entry exists already.")
    store.system_log("intelligence_added", {k: b.get(k) for k in ("type", "value", "status", "reason", "ref")})
    return {"ok": True}


@api("POST", r"intel/(\d+)/remove", "admin")
def intel_remove(h, i):
    h.body()
    e = need("SELECT * FROM intel WHERE id=?", i)
    store.run("DELETE FROM intel WHERE id=?", i)
    intel.count(e["source_id"])
    store.system_log("intelligence_removed", {k: e[k] for k in ("type", "value", "status", "reason", "ref")})
    return {"ok": True}


@api("POST", "intel/sources", "admin")
def intel_source(h):
    return {"id": intel.save_source(h.body())}


@api("POST", r"intel/sources/(\d+)/(enable|disable|refresh)", "admin")
def intel_switch(h, i, what):
    h.body()
    if what == "refresh":
        return intel.refresh(int(i))
    store.update("intel_sources", int(i), enabled=int(what == "enable"))
    store.system_log("intelligence_source_" + what, {"source": int(i)})
    return {"ok": True}


@api("PUT", r"intel/sources/(\d+)/load", "admin")
def intel_load(h, i):
    p = h.receive_file()
    try:
        return intel.load(int(i), p.read_bytes())
    finally:
        p.unlink(missing_ok=True)


# ---- linked databases, reference websites, infrastructure ----

@api("GET", "connect")
def connect(h):
    return {"links": linkdb.public(), "kinds": linkdb.KINDS, "uses": linkdb.COLUMNS, "sites": refs.public()}


@api("POST", "dblinks/test")
def dblink_test(h):
    return linkdb.test(h.body())


@api("POST", "dblinks/columns")
def dblink_columns(h):
    return linkdb.columns(h.body())


@api("POST", "dblinks", "admin")
def dblink_save(h):
    return {"id": linkdb.save(h.body(), h.user["name"])}


@api("POST", r"dblinks/(\d+)/(read|on|off|remove)", "admin")
def dblink_do(h, i, what):
    h.body()
    l = linkdb.one(i)
    if what == "read":
        linkdb.read(l["id"])
    elif what == "remove":
        linkdb.remove(l["id"])
    else:
        store.update("db_links", l["id"], enabled=int(what == "on"))
        store.system_log("database_link_" + what, {"name": l["name"]})
    return {"ok": True}


@api("POST", "refs/detect", "admin")
def ref_detect(h):
    b = h.body()
    return discover.detect(b.get("address"), b.get("key"), b.get("example"))


@api("POST", "refs", "admin")
def ref_add(h):
    return {"id": discover.save(h.body(), h.user["name"])}


@api("POST", "refs/free", "admin")
def ref_free(h):
    """Switch on every website that needs no key."""
    h.body()
    n = 0
    for r in refs.public():
        if r["key"] != "needed" and not r["enabled"]:
            refs.switch(r["id"], True)
            n += 1
    return {"on": n}


@api("GET", r"tuning")
def tuning_get(h):
    return tuning.public()


@api("POST", r"tuning", "admin")
def tuning_save(h):
    tuning.save(h.body())
    return tuning.public()


@api("POST", r"tuning/reset", "admin")
def tuning_reset(h):
    tuning.reset(h.body().get("part"))
    return tuning.public()


@api("POST", r"refs/([\w-]+)/(on|off|test|key|remove)", "admin")
def ref_do(h, i, what):
    b = h.body()
    if what in ("on", "off"):
        refs.switch(i, what == "on")
    elif what == "test":
        return refs.test(i)
    elif what == "key":
        refs.set_key(i, b.get("key"))
    else:
        refs.remove(i)
    return {"ok": True}


def case_sites_of(cid, only=None):
    store.case_dir(cid)
    return [s for s in profile.sites(cid) if not only or s["id"] == int(only)]


@api("GET", r"cases/([\w-]+)/infra")
def infra_get(h, cid):
    return infra.case(case_sites_of(cid, h.query.get("site")))


@api("GET", r"sites/(\d+)/refs")
def site_refs(h, i):
    s = store.one("SELECT * FROM sites WHERE id=?", int(i))
    if not s:
        raise KeyError("Not found")
    return refs.about(s)


@api("GET", r"sites/(\d+)/scan")
def site_scan(h, i):
    return scan.public(need("SELECT * FROM sites WHERE id=?", i))


@api("POST", r"sites/(\d+)/scan")
def site_scan_start(h, i):
    h.body()
    s = need("SELECT * FROM sites WHERE id=?", i)
    scan.start(s, h.user["name"])
    return scan.public(s)


@api("POST", r"cases/([\w-]+)/infra/ask")
def infra_ask(h, cid):
    b = h.body()
    ss = case_sites_of(cid, b.get("site"))
    if not refs.on():
        raise ValueError("No reference website is switched on. Solution: open Connections and switch on at least one.")
    n = refs.request(ss, bool(b.get("again")))
    store.audit(cid, h.user["name"], "reference_websites_asked", {"questions": n, "websites": [r["name"] for r in refs.on()]})
    return {"asked": n, "skipped": [s["host"] for s in ss if not refs.questions(s)]}


@api("GET", "rules")
def rules_get(h):
    k = knowledge.get()
    return {"rules": k, "groups": knowledge.GROUPS, "own": knowledge.OWN.exists(), "methods": scoring.METHODS}


@api("POST", "rules", "admin")
def rules_save(h):
    try:
        k = knowledge.save(h.body())
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError("The rules are not complete: %s" % e)
    return {"version": k["version"], "id": k["id"]}


@api("POST", "rules/try", "analyst")
def rules_try(h):
    """What these scoring rules would change on the websites already analysed. Nothing is saved."""
    k = h.body()
    try:
        knowledge.check(k)
        return scoring.preview(k)
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError("The rules are not complete: %s" % e)


@api("POST", "rules/reset", "admin")
def rules_reset(h):
    h.body()
    k = knowledge.reset()
    return {"version": k["version"], "id": k["id"]}


@api("GET", "public/portal", "open")
def portal_state(h):
    return {"on": portal.on(), "speech": (portal.MODEL / "model.bin").is_file(), "demo": bool(config.demo_hosts()), "longest": portal.LONGEST, "notice": portal.NOTICE}


@api("GET", "public/office", "open")
def office(h):
    return portal.office()


@api("POST", "office", "admin")
def office_save(h):
    return portal.save_office(h.body())


@api("POST", "public/request", "open")
def data_request(h):
    return portal.ask(h.body(), h.client_address[0])


@api("GET", "requests")
def data_requests(h):
    return store.rows("SELECT * FROM requests ORDER BY done IS NOT NULL, id DESC LIMIT 200")


@api("POST", r"requests/(\d+)/done", "analyst")
def data_request_done(h, i):
    return portal.answered(int(i), h.body().get("answer"), h.user["name"])


@api("GET", "stats")
def stats(h):
    """The figures behind the charts on the start page."""
    level, kind, by = {}, {}, {}
    for c in store.rows("SELECT id FROM cases"):
        for s in profile.sites(c["id"]):
            b = brief(s)
            if b.get("score"):
                level[b["score"]["level"]] = level.get(b["score"]["level"], 0) + 1
                x = by.setdefault(c["id"], {})
                x[b["score"]["level"]] = x.get(b["score"]["level"], 0) + 1
            if b.get("type"):
                kind[b["type"]] = kind.get(b["type"], 0) + 1
    return {"cases": by, "levels": [[x["name"], level.get(x["name"], 0)] for x in knowledge.get()["levels"]], "types": sorted(kind.items(), key=lambda x: -x[1]), "categories": [[r["c"], r["n"]] for r in store.rows("SELECT category AS c, COUNT(*) AS n FROM complaints WHERE category<>'' GROUP BY c ORDER BY n DESC LIMIT 8")]}


@api("PUT", "public/audio", "open")
def portal_audio(h):
    if h.query.get("consent") != portal.NOTICE:
        raise ValueError("Tick the consent first.")
    if h.length() > portal.MAX_AUDIO or not portal.on():
        raise ValueError("The recording is larger than 25 MB." if portal.on() else "The complaint page is switched off.")
    return portal.hear(h.receive_file(), h.query.get("name", ""), h.query.get("language"), h.client_address[0])


@api("GET", r"public/audio/([\w-]{10,40})", "open")
def portal_heard(h, i):
    return portal.heard(i)


@api("POST", "public/complaint", "open")
def portal_register(h):
    return portal.register(h.body(), h.client_address[0])


@api("GET", r"public/ticket/([\w-]{6,40})", "open")
def portal_ticket(h, t):
    return portal.status(t, h.client_address[0])


@api("GET", "tickets")
def ticket_list(h):
    return {"on": portal.on(), "tickets": portal.tickets()}


@api("POST", "tickets/(on|off)", "admin")
def portal_switch(h, what):
    h.body()
    store.set_setting("portal_on", what == "on")
    store.system_log("public_portal_" + what)
    return {"on": portal.on()}


PACKED = {"application/json", "text/html", "text/css", "text/plain", "text/javascript", "application/javascript", "image/svg+xml"}


class Server(ThreadingHTTPServer):
    daemon_threads, request_queue_size, room = True, 64, threading.BoundedSemaphore(200)  # more open connections than this are turned away

    def process_request(self, request, address):
        if not self.room.acquire(timeout=2):
            return self.shutdown_request(request)
        try:
            super().process_request(request, address)
        except BaseException:
            self.room.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.room.release()

    def handle_error(self, request, address):
        if not isinstance(sys.exc_info()[1], ConnectionError):  # the other side hung up: nothing to report
            super().handle_error(request, address)


class Handler(BaseHTTPRequestHandler):
    server_version, sys_version, protocol_version = "Cyber Patrolling", "", "HTTP/1.1"
    timeout, disable_nagle_algorithm, wbufsize = 60, True, 65536

    def log_message(self, *a):
        pass

    def length(self):
        """The announced size. Anything but a plain number is refused: a negative one would read without end."""
        v = (self.headers.get("Content-Length") or "0").strip()
        if not re.fullmatch(r"[0-9]{1,15}", v) or self.headers.get("Transfer-Encoding"):
            self.close_connection = True
            raise ValueError("Bad request.")
        return int(v)

    def body(self):
        n = self.length()
        if n > 1_000_000:
            raise ValueError("Request too large.")
        self.consumed = True
        try:
            d = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            raise ValueError("Bad request.")
        if not isinstance(d, dict):
            raise ValueError("Bad request.")
        return d

    def receive_file(self):
        n = self.length()
        if n > config.MAX_UPLOAD:
            raise ValueError("The file is larger than 50 MB.")
        p = config.STAGING / uuid.uuid4().hex
        self.consumed = True
        try:
            with open(p, "wb") as f:
                while n > 0:
                    b = self.rfile.read(min(n, 1 << 20))
                    if not b:
                        break
                    f.write(b)
                    n -= len(b)
        except OSError:  # too slow, or the other side hung up
            n = max(n, 1)
        if n:
            p.unlink(missing_ok=True)
            self.close_connection = True
            raise ValueError("The upload was interrupted.")
        return p

    def send(self, data, ctype="application/json", code=200, name=None, tag=None):
        if tag and self.headers.get("If-None-Match") == tag:
            data, code = b"", 304
        self.send_response(code)
        if len(data) > 2000 and not name and ctype.split(";")[0] in PACKED and "gzip" in (self.headers.get("Accept-Encoding") or ""):
            data = gzip.compress(data, 4, mtime=0)
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Vary", "Accept-Encoding")
        if tag:
            self.send_header("ETag", tag)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-cache" if tag else "no-store")
        self.send_header("Permissions-Policy", "camera=(), geolocation=(), microphone=(self)")
        self.send_header("Content-Security-Policy", ("" if config.demo_hosts() else "frame-ancestors 'self'; ") + "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; frame-src 'self'; form-action 'none'; base-uri 'none'")
        if name:
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(name))
        if not getattr(self, "consumed", True) and (self.headers.get("Content-Length") or "0") != "0":
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)
        return self

    def send_site(self, data, kind, rules):
        """One file of a saved website, with its own strict rules and nothing of the app's."""
        self.send_response(200)
        for k, v in (("Content-Type", kind), ("Content-Length", str(len(data))), ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"), ("Cache-Control", "no-store"), ("X-DNS-Prefetch-Control", "off"),
                     ("Access-Control-Allow-Origin", "null"), ("Permissions-Policy", "camera=(), geolocation=(), microphone=(), fullscreen=()"), ("Content-Security-Policy", ("" if config.demo_hosts() else "frame-ancestors 'self'; ") + rules)):
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)
        return self

    def send_path(self, p):
        """Stream a large file."""
        self.send_response(200)
        for k, v in (("Content-Type", "application/octet-stream"), ("Content-Length", str(p.stat().st_size)), ("X-Content-Type-Options", "nosniff"), ("Cache-Control", "no-store"), ("Content-Disposition", "attachment; filename*=UTF-8''" + quote(p.name))):
            self.send_header(k, v)
        self.end_headers()
        with open(p, "rb") as f:
            shutil.copyfileobj(f, self.wfile, 1 << 20)
        return self

    def handle_any(self):
        self.consumed = False
        u = urlsplit(self.path)
        self.query = {k: v[0] for k, v in parse_qs(u.query, keep_blank_values=True).items()}
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        if self.server.local_only and host not in ("127.0.0.1", "localhost", "::1"):
            return self.send(b"Open this app as http://127.0.0.1", "text/plain", 403)  # stops DNS rebinding
        method = "GET" if self.command == "HEAD" else self.command
        if method != "GET" and self.headers.get("X-App") != "patrol":
            return self.send(b'{"error":"Refused"}', code=403)  # other websites cannot set this header
        try:
            if u.path.startswith("/api/"):
                for m, rx, fn, role in ROUTES:
                    hit = rx.match(unquote(u.path))
                    if hit and m == method:
                        self.user = auth.user(self.headers.get("X-Token"))
                        if role != "open":
                            if not self.user:
                                return self.send(b'{"error":"Sign in first."}', code=401)
                            if auth.ROLES.index(self.user["role"]) < auth.ROLES.index(role):
                                return self.send(json.dumps({"error": "Your role (%s) does not allow this. It needs the role %s." % (self.user["role"], role)}).encode(), code=403)
                        store.ACTOR.name = self.user and self.user["name"]
                        r = fn(self, *hit.groups())
                        return r if r is self else self.send(json.dumps(r, ensure_ascii=False).encode())
                raise KeyError("Not found")
            m = re.fullmatch(r"/site/([\w-]{20,60})/(.+)", unquote(u.path))
            if m and method == "GET":
                return self.send_site(*fullsite.read(m[1], m[2]))
            p = (config.ROOT / "web" / (unquote(u.path).lstrip("/") or "index.html")).resolve()
            if method != "GET" or (config.ROOT / "web").resolve() not in p.parents or not p.is_file():
                raise KeyError("Not found")
            st = p.stat()
            return self.send(p.read_bytes(), mimetypes.guess_type(p.name)[0] or "application/octet-stream", tag='"%x-%x"' % (st.st_mtime_ns, st.st_size))
        except KeyError as e:
            self.send(json.dumps({"error": str(e.args[0]) if e.args else "Not found"}).encode(), code=404)
        except (ValueError, RuntimeError) as e:
            self.send(json.dumps({"error": getattr(e, "error", str(e)), "fix": getattr(e, "fix", "")}).encode(), code=400)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            traceback.print_exc()
            self.send(b'{"error":"The app hit an internal error. Details are in the terminal window."}', code=500)

    do_GET = do_POST = do_PUT = do_HEAD = handle_any


def serve(host, port):
    store.init()
    doubles = intake.prepare()
    waiting = " ".join(x["again"] or "" for x in store.rows("SELECT again FROM sources WHERE status='processing'"))
    for p in config.STAGING.iterdir():  # a received file whose import was cut off is still needed
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
        elif p.name not in waiting:
            p.unlink(missing_ok=True)
    auth.start()
    intel.start()
    linkdb.start()
    refs.start()
    graph.start()
    if doubles:
        threading.Thread(target=graph.rebuild, daemon=True).start()
    families.start()
    scan.begin()
    ai_setup.begin()
    portal.before()
    pipeline.resume()
    jobs.start()
    runs.start()
    monitor.ensure()
    portal.resume()
    s = Server((host, port), Handler)
    s.daemon_threads = True
    s.local_only = host in ("127.0.0.1", "localhost") and not os.environ.get("PATROL_ANY_HOST")
    try:
        s.serve_forever()
    finally:
        ai_setup.stop()
