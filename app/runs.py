"""Automation: one press runs every selected step for a case or a single complaint, then monitoring repeats it for changes.

The person who starts a run approves its captures; that approval is written to the case log. A run never publishes, submits or
pays anything, and it never writes a notice: dangerous websites wait on the flagged list for a person.
"""
import json
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime, timedelta, timezone

from . import infra, intel, jobs, linkdb, live, llm, monitor, notices, outputs, pipeline, profile, refs, store

STAGES = [("extract", "Find websites and identifiers"), ("capture", "Capture pages and screenshots"), ("domain", "Domain and hosting details"), ("refs", "Ask the reference websites"), ("intel", "Compare with local intelligence and blacklists"),
          ("infra", "Connect shared infrastructure"), ("payment", "Payment modes and payment red flags"), ("risk", "Website red flags and risk score"), ("classify", "Website type and fraud type"), ("notice", "Move dangerous websites to the flagged list"), ("monitor", "Add to live monitoring")]
OUTPUTS = [("zip", "ZIP with all evidence"), ("pdf", "PDF report"), ("txt", "TXT result file"), ("xlsx", "Excel table"), ("csv", "CSV table")]
FRESH = 24 * 3600
_wake, _cancel, _lock = threading.Event(), set(), threading.Lock()


class Cancelled(Exception):
    pass


def clean(o):
    """Accept only known options; checkboxes arrive as true or false."""
    o = o if isinstance(o, dict) else {}
    out = {k: bool(o.get(k)) for k, _ in STAGES + OUTPUTS}
    out.update(model=bool(o.get("model")), mode=o.get("mode") if o.get("mode") in ("local", "cloud") else "rules", reuse=bool(o.get("reuse", True)), live=bool(o.get("live")))
    if out["mode"] == "rules":
        out["model"] = False
    try:
        out["hours"] = monitor.hours_of(o.get("hours") or 24)
    except ValueError:
        if out["monitor"]:
            raise
        out["hours"] = 24
    out["watch"] = monitor.clean(o.get("watch", monitor.DEFAULT)) if out["monitor"] else []
    if not any(out[k] for k, _ in STAGES + OUTPUTS):
        raise ValueError("Tick at least one box.")
    return out


def create(targets, options, who, batch=None):
    """targets: [(case_id, complaint_id or None)]"""
    opt, ids = clean(options), []
    batch = batch or store.date_time_id()
    for case_id, cid in targets:
        store.case_dir(case_id)
        if cid and not store.one("SELECT 1 AS x FROM complaints WHERE id=? AND case_id=?", cid, case_id):
            raise KeyError("Complaint not found")
        if store.one("SELECT 1 AS x FROM runs WHERE case_id=? AND status IN ('queued','running') AND complaint_id IS ?", case_id, cid):
            raise ValueError("This case is already being processed.")
        mine = {**opt, "monitor": opt["monitor"] and not cid}  # for a single complaint the person is asked after the analysis
        ids.append(_new(batch, case_id, cid, mine, who))
        store.audit(case_id, who, "run_requested", {"run": ids[-1], "complaint": cid, "options": opt, "captures_approved_by": who if opt["capture"] else None})
    _wake.set()
    return {"batch": batch, "runs": ids}


def _new(batch, case_id, cid, opt, who):
    steps = [{"key": k, "label": l, "state": "waiting" if opt.get(k) else "skipped", "detail": "" if opt.get(k) else "Not selected"} for k, l in STAGES]
    if cid:
        next(s for s in steps if s["key"] == "monitor").update(detail="You are asked after the analysis")
    steps.append({"key": "outputs", "label": "Write and hash the output files", "state": "waiting" if any(opt[k] for k, _ in OUTPUTS) else "skipped", "detail": "" if any(opt[k] for k, _ in OUTPUTS) else "Not selected"})
    return store.run("INSERT INTO runs(batch,case_id,complaint_id,options,steps,status,who,created) VALUES(?,?,?,?,?,?,?,?)", batch, case_id, cid, json.dumps(opt), json.dumps(steps), "queued", who, store.now())


def cancel(rid):
    r = store.one("SELECT * FROM runs WHERE id=?", rid)
    if not r or r["status"] not in ("queued", "running"):
        raise ValueError("This run has already finished.")
    if r["status"] == "queued":
        store.update("runs", rid, status="cancelled", finished=store.now())
    _cancel.add(rid)
    store.audit(r["case_id"], None, "run_cancelled", {"run": rid})


def start():
    for r in store.rows("SELECT id,case_id,steps,restarts FROM runs WHERE status='running'"):  # the app was closed in the middle: go on where it stopped
        steps, again = json.loads(r["steps"]), r["restarts"] < jobs.AGAIN
        for s in steps:
            if s["state"] == "running" or s["state"] == "waiting" and not again:
                s.update(state="waiting" if again else "error", detail="Goes on after a restart" if again else "The app was closed during this run. Start it again.")
        store.update("runs", r["id"], status="queued" if again else "failed", steps=steps, restarts=r["restarts"] + 1, finished=None if again else store.now())
        store.audit(r["case_id"], "system", "run_resumed" if again else "run_failed", {"run": r["id"]})
    threading.Thread(target=_loop, daemon=True).start()
    threading.Thread(target=_feeds, daemon=True).start()


def _loop():
    while True:  # one failed look into the database must not end all later runs
        try:
            _next()
        except Exception as e:
            print("runs:", repr(e), flush=True)
            time.sleep(3)


def _next():
    r = store.one("SELECT * FROM runs WHERE status='queued' ORDER BY id LIMIT 1")
    if not r:
        _wake.wait(5)
        _wake.clear()
        return
    try:
        Run(r).go()
    except Exception as e:
        store.update("runs", r["id"], status="failed", finished=store.now())
        store.audit(r["case_id"], "system", "run_failed", {"run": r["id"], "error": str(e)[:300]})
        print("run:", repr(e), flush=True)


class Run:
    def __init__(self, r):
        self.early = {}  # host: a look-up that began while the pages opened
        self.r, self.opt, self.steps, self.case, self.cid = r, json.loads(r["options"]), json.loads(r["steps"]), r["case_id"], r["complaint_id"]
        self.warned, self.key = False, "run:%d" % r["id"]

    def set(self, key, state, detail=""):
        s = next(s for s in self.steps if s["key"] == key)
        if s["state"] != state:
            self.say("step", s["label"] + (": " + detail if detail else ""), "busy" if state == "running" else "bad" if state == "error" else state, step=key)
        s.update(state=state, detail=detail)
        store.update("runs", self.r["id"], steps=self.steps)

    def say(self, stage, text, state="ok", **more):
        """For the person who watches this one run. A run over a whole file stays quiet and works by itself."""
        if self.opt.get("live"):
            live.say(self.key, stage, text, state, **more)

    def follow(self, jid, s, old=False):
        if not self.opt.get("live"):
            return
        live.follow(self.key, "job:%d" % jid, s["host"])
        j = old and store.one("SELECT folder, finished FROM jobs WHERE id=?", jid)
        if j:
            self.say("page", "%s: captured %s, used again" % (s["host"], j["finished"][:16].replace("T", " ") + " UTC"))
            f = store.case_dir(self.case) / "captures" / (j["folder"] or "none") / "screenshot.png"
            if f.is_file():
                live.place(self.key, f.parent)
                self.say("picture", "Screenshot of the whole page", pic=f.name, sha256=store.sha256_file(f), of=s["host"])

    def alive(self):
        if self.r["id"] in _cancel:
            raise Cancelled

    def scope(self):
        return profile.sites(self.case, self.cid)

    def go(self):
        rid = self.r["id"]
        store.update("runs", rid, status="running")
        now = None
        try:
            for key, fn in (("extract", self.extract), ("capture", self.capture), ("domain", self.domain), ("refs", self.refs), ("analysis", self.analysis), ("notice", self.notice), ("monitor", self.monitor), ("outputs", self.outputs)):
                self.alive()
                now = key
                keys = [k for k in ("intel", "infra", "payment", "risk", "classify") if self.opt.get(k)] if key == "analysis" else [key] if any(s["key"] == key and s["state"] == "waiting" for s in self.steps) else []
                if not keys:
                    continue
                for k in keys:
                    self.set(k, "running")
                try:
                    detail = fn()
                    for k in keys:
                        self.set(k, "ok", detail if isinstance(detail, str) else (detail or {}).get(k, ""))
                except Cancelled:
                    raise
                except Exception as e:  # one failed step must not lose the others
                    self.warned = True
                    for k in keys:
                        self.set(k, "error", str(e)[:400])
            status = "warnings" if self.warned else "done"
        except Cancelled:
            for s in self.steps:
                if s["state"] in ("running", "waiting"):
                    s.update(state="skipped", detail="Cancelled")
            store.update("runs", rid, steps=self.steps)
            status = "cancelled"
        _cancel.discard(rid)
        store.update("runs", rid, status=status, finished=store.now())
        store.audit(self.case, "system", "run_finished", {"run": rid, "status": status, "last_step": now})

    def extract(self):
        while store.one("SELECT 1 AS x FROM sources WHERE case_id=? AND status='processing'", self.case):
            self.alive()
            time.sleep(.5)
        note = ""
        if self.opt["model"]:
            ids = [self.cid] if self.cid else [c["id"] for c in store.rows("SELECT id FROM complaints WHERE case_id=?", self.case)]

            def tell(t):
                self.alive()
                self.set("extract", "running", "The model is reading. " + t)
            n, found, err = pipeline.read_stories(self.case, ids, self.opt["mode"], tell)
            note = " The model read %d complaint(s) and added %d identifier(s)." % (n, found)
            if err:
                self.warned = True
                note += " It stopped: " + err
        bad = store.rows("SELECT name,status,validation,steps FROM sources WHERE case_id=? AND kind<>'capture' AND status IN ('invalid','quarantined','failed')", self.case)
        if bad and not store.one("SELECT 1 AS x FROM sources WHERE case_id=? AND kind<>'capture' AND status='processed'", self.case):
            raise RuntimeError("%s was not accepted. %s" % (bad[0]["name"], next((x["detail"] for x in json.loads(bad[0]["steps"]) if x["state"] == "error"), "")))
        profile.collect(self.case)
        n = len(self.scope())
        return "%d website address(es) found.%s" % (n, note) if n else "No website address found." + note

    def capture(self):
        todo, reused, bad, mine = {}, 0, [], {}
        cut = (datetime.now(timezone.utc) - timedelta(seconds=FRESH)).isoformat(timespec="seconds")
        for s in self.scope():
            old = store.one("SELECT * FROM jobs WHERE case_id=? AND url=? AND status='done' AND outcome IN ('ok','partial','login_required','private_profile','account_suspended','domain_expired','blocked_unsafe','download_blocked') ORDER BY id DESC LIMIT 1", self.case, s["url"]) if self.opt["reuse"] else None
            if old and old["finished"] >= cut:
                mine[s["id"]], reused = old["id"], reused + 1
                self.follow(old["id"], s, True)
                continue
            try:
                open_ = store.one("SELECT id,status FROM jobs WHERE case_id=? AND url=? AND status IN ('awaiting','queued','running')", self.case, s["url"])
                jid = open_["id"] if open_ else jobs.request(self.case, s["url"], "", "", self.r["who"])
                if not open_ or open_["status"] == "awaiting":
                    jobs.decide(jid, True, self.r["who"])
                todo[jid] = mine[s["id"]] = jid
                self.follow(jid, s)
            except ValueError as e:
                bad.append("%s: %s" % (s["url"][:80], e))
        total = len(todo)
        if todo and any(s["key"] == "domain" and s["state"] == "waiting" for s in self.steps):
            self.ahead()
        while todo:
            self.alive_or_stop(todo)
            busy = {j["id"] for j in store.rows("SELECT id FROM jobs WHERE case_id=? AND status IN ('queued','running')", self.case)}
            todo = {j: j for j in todo if j in busy}
            away = todo and not jobs.connected() and store.one("SELECT 1 AS x FROM jobs WHERE case_id=? AND status='queued' AND detail=?", self.case, jobs.NO_LINE)
            self.set("capture", "running", "%d of %d pages finished%s" % (total - len(todo), total, ". " + jobs.NO_LINE if away else ""))
            if todo:
                time.sleep(1)
        ok = 0
        for sid, jid in mine.items():
            store.update("sites", sid, job_id=jid)
            j = store.one("SELECT outcome FROM jobs WHERE id=?", jid)
            ok += j["outcome"] == "ok"
        self.set("capture", "running", "Reading QR codes")
        for s in self.scope():
            self.alive()
            profile.read_qr(s)
        if bad:
            self.warned = True
        return "%d page(s) captured, %d recorded as not reachable or restricted%s%s" % (ok, len(mine) - ok, ", %d reused from the last 24 hours" % reused if reused else "", ". Refused: " + "; ".join(bad[:3]) if bad else "")

    def alive_or_stop(self, todo):
        if self.r["id"] in _cancel:
            for j in todo:  # the page that is open now is closed as well
                try:
                    jobs.stop(j, "system")
                except ValueError:
                    pass
            raise Cancelled

    def line(self, step):
        """Without a connection a run waits instead of writing down that nothing answered."""
        while any(jobs.outside(s["url"]) for s in self.scope()) and not jobs.connected():
            self.alive()
            self.set(step, "running", jobs.NO_LINE)
            time.sleep(2)

    def ahead(self):
        """The domains are looked up while the pages open: both mostly wait for the network."""
        cut = (datetime.now(timezone.utc) - timedelta(seconds=FRESH)).isoformat(timespec="seconds")

        def one(h):
            if self.r["id"] in _cancel or not jobs.connected():
                raise RuntimeError("not asked")
            r = profile.look_up(h)
            if not jobs.connected(True):
                raise RuntimeError("the connection broke")
            return r
        pool = ThreadPoolExecutor(2)
        for h in dict.fromkeys(s["host"] for s in self.scope()):
            f = self.opt["reuse"] and profile.facts(h)
            if not (f and f[0]["time"] >= cut):
                self.early[h] = pool.submit(one, h)
        pool.shutdown(wait=False)

    def look_up(self, h):
        f = self.early.pop(h, None)
        if f:
            try:
                return f.result()
            except Exception:  # asked again in its own step
                pass
        return profile.look_up(h)

    def side_by_side(self, step, fn, items, most):
        """Several at a time, each as soon as it is ready: (item, None or the error). A cancelled run starts no new ones."""
        pool = ThreadPoolExecutor(most)
        try:
            jobs = {pool.submit(fn, x): x for x in items}
            if jobs:
                self.set(step, "running", "%d side by side, %d in all" % (min(most, len(jobs)), len(jobs)))
            left = set(jobs)
            while left:
                self.alive()
                done, left = wait(left, timeout=1, return_when=FIRST_COMPLETED)
                for j in done:
                    yield jobs[j], j.exception()
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    def domain(self):
        hosts, n, reused, bad = list(dict.fromkeys(s["host"] for s in self.scope())), 0, 0, []
        cut = (datetime.now(timezone.utc) - timedelta(seconds=FRESH)).isoformat(timespec="seconds")
        todo = []
        for h in hosts:
            f = self.opt["reuse"] and profile.facts(h)
            if f and f[0]["time"] >= cut and h not in self.early:
                reused += 1
            else:
                todo.append(h)
        for again in (True, True, False):
            self.line("domain")
            lost = []
            for h, e in self.side_by_side("domain", self.look_up, todo, 4):
                self.set("domain", "running", "%d of %d: %s" % (reused + n + len(bad) + len(lost) + 1, len(hosts), h))
                if e and again and jobs.outside("http://" + h) and not jobs.connected(True):
                    lost.append(h)  # the connection broke in the middle: this one is asked again
                elif isinstance(e, RuntimeError):
                    bad.append("%s: %s" % (h, e))
                elif e:
                    raise e
                else:
                    n += 1
                    self.say("domain", _domain_line(h))
            if not lost:
                break
            todo = lost
        self.warned |= bool(bad)
        return "%d domain(s) looked up%s%s" % (n, ", %d reused from the last 24 hours" % reused if reused else "", ". Failed: " + "; ".join(bad[:3]) if bad else "")

    def refs(self):
        """Ask what is missing, wait at most three minutes; slower websites go on answering in the background."""
        names, ss = [r["name"] for r in refs.on()], self.scope()
        if not names:
            return "No reference website is switched on. Open Connections to choose them"
        self.line("refs")
        n = refs.request(ss)
        end = time.time() + 180
        while (left := refs.open_questions(ss)) and time.time() < end:
            self.alive()
            self.set("refs", "running", "%d question(s) left" % left)
            time.sleep(1)
        out = {q for s in ss for q in refs.questions(s, True)}
        store.audit(self.case, "system", "reference_websites_asked", {"run": self.r["id"], "websites": names, "questions": n})
        return "%s asked about %d value(s), %d new question(s)%s" % (", ".join(names), len(out), n, ". %d still open: their answers appear later under Infrastructure" % left if left else "") if out else "No public website in this case to ask about"

    def analysis(self):
        ss = self.scope()
        for s in ss:  # link captures that were made by hand
            if not s["job_id"]:
                j = store.one("SELECT id FROM jobs WHERE case_id=? AND url=? AND status='done' ORDER BY id DESC LIMIT 1", self.case, s["url"])
                if j:
                    store.update("sites", s["id"], job_id=j["id"])
        res, first = [], next(k for k in ("intel", "infra", "payment", "risk", "classify") if self.opt.get(k))
        prepared = {}
        def prepare_one(site):
            prepared[site["id"]] = profile.prepare(site, include_keys=True)
        for s, e in self.side_by_side(first, prepare_one, ss, min(2, len(ss)) or 1):  # bounded: page evidence can be large
            if e:
                raise e
        for i, s in enumerate(self.scope()):
            self.alive()
            self.set(first, "running", "%d of %d: %s" % (i + 1, len(ss), s["host"]))
            p = profile.analyse(s, self.opt, self.opt["mode"], prepared=prepared.get(s["id"]))
            res.append(p)
            sc, hit = p.get("score"), [f["label"] for f in sorted(p.get("flags") or [], key=lambda f: -f["weight"]) if f["state"] == "hit"]
            if sc:
                self.say("risk", "%s: risk %s, %d of 100. %s" % (s["host"], sc["level"], sc["percent"], "; ".join(hit[:4]) or "No red flag"), "warn" if sc["level"] in ("High", "Critical") else "ok")
        tally = lambda xs: ", ".join("%d %s" % (list(xs).count(x), x) for x in dict.fromkeys(xs)) or "nothing to assess"
        err = next((p["classification"]["model"]["error"] for p in res if p.get("classification") and (p["classification"].get("model") or {}).get("error")), None)
        if err and self.opt["model"]:
            self.warned = True
        return {"intel": tally([p["intel"]["status"] for p in res if p.get("intel")]), "infra": self.connected() if self.opt.get("infra") else "",
                "payment": "%d website(s) show payment details" % sum(bool((p.get("payment") or {}).get("present")) for p in res), "risk": tally([p["score"]["level"] for p in res if p.get("score")]),
                "classify": tally([p["classification"]["type_label"] for p in res if p.get("classification")]) + (". The model did not answer: " + err if err else "")}

    def connected(self):
        g = {x["key"]: x for x in infra.case(self.scope())["groups"]}
        n = lambda k: sum(r["strength"] == k for r in g["related"]["rows"])
        return "%d related domain(s) by a strong, %d by a medium and %d by a weak connection, %d cluster(s)" % (n("strong"), n("medium"), n("weak"), g["clusters"]["total"])

    def notice(self):
        n = sum(notices.flag(s) for s in self.scope() if s["analysed"])
        return "%d website(s) wait for your decision. A notice is generated only after approval" % n if n else "No website waits for a decision"

    def monitor(self):
        ss = [s for s in self.scope() if s["analysed"]]
        todo = [s["id"] for s in ss if (json.loads(s["profile"]).get("classification") or {}).get("type") != "benign"]
        if not todo:
            return "No website to add"
        r = monitor.add(todo, self.opt["watch"], self.opt["hours"], self.r["who"])
        if r["failed"]:
            self.warned = True
        return "%d website(s) added%s%s%s" % (len(r["added"]), ", %d already on the list" % len(r["already"]) if r["already"] else "", ", %d harmless left out" % (len(ss) - len(todo)) if len(ss) > len(todo) else "", ". Not confirmed as started: " + ", ".join(r["failed"]) if r["failed"] else "")

    def outputs(self):
        if self.opt.get("live"):
            f = store.case_dir(self.case) / "results" / ("run_%d_steps.json" % self.r["id"])
            f.write_text(json.dumps(live.events(self.key), ensure_ascii=False, indent=1), encoding="utf-8")
        folder, files, problems = outputs.build(self.case, self.cid, self.opt, self.r, lambda t: (self.alive(), self.set("outputs", "running", t)))
        store.update("runs", self.r["id"], folder=folder, outputs=files)
        if problems:
            self.warned = True
        return "%d file(s) written, each with its SHA-256, list signed" % len(files) + (". " + "; ".join(problems) if problems else "")


def _domain_line(h):
    f = profile.facts(h)
    d = f[0] if f else {}
    d = d.get("data") or d
    d = json.loads(d) if isinstance(d, str) else d
    reg, ips = d.get("registration") or {}, d.get("ips") or []
    return "%s: %s" % (h, ", ".join(x for x in ("registered " + str(reg["created"])[:10] if reg.get("created") else "", "registrar " + reg["registrar"] if reg.get("registrar") else "",
                                                "server %s (%s)" % (ips[0]["ip"], ips[0].get("organisation") or ips[0].get("as_name") or "owner unknown") if ips else "") if x) or "no public details")


# ---- blacklist feeds ----

def _feeds():
    while True:
        time.sleep(60)
        try:
            old = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(timespec="seconds")
            for x in store.rows("SELECT * FROM intel_sources WHERE enabled=1 AND url<>'' AND (updated IS NULL OR updated<?) AND error IS NULL", old):
                try:
                    intel.refresh(x["id"])
                except ValueError as e:
                    print("feed:", e, flush=True)
            linkdb.daily(old)
        except Exception as e:
            print("feed:", repr(e), flush=True)
