"""Case control for captures: validate, approve, queue with per-site limits, isolate, verify the transfer, store, extract."""
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

from . import archive, config, live, obscura, pipeline, plans, rules, store, tuning

SITE_GAP = 10       # seconds between two captures of the same site
PAGE_TIMEOUT = 30   # seconds for a page to start
AGAIN = 3           # so often is work taken up again after the app was closed
WINDOW_TIME = 180   # a person has this long to answer a bot check
HARD_TIMEOUT = 150  # a hung Chromium hands off to the small browser sooner
CAPTURE_WORKERS = 5  # run up to five independent capture browsers at once
_last, _wake, _turn = {}, threading.Event(), [0]


NET_FAILED = {"dns_failure", "timeout", "page_unavailable", "error"}  # these can also mean that this computer lost its connection
_running, _run_lock, _stopped, _net = {}, threading.Lock(), set(), {"time": 0.0, "ok": True}
NO_LINE = "Waiting for the internet connection. It goes on by itself"


class Offline(Exception):
    """This computer has no connection: the website is not judged, the capture waits."""


class Stopped(Exception):
    """An officer ended the capture."""


def connected(fresh=False):
    """Is there a way out? Direct, by name service only (offices that allow nothing else), or by a proxy. Remembered for 5 seconds."""
    if not fresh and time.time() - _net["time"] < 5:
        return _net["ok"]
    ok = False
    for ip in ("1.1.1.1", "8.8.8.8", "9.9.9.9"):
        try:
            socket.create_connection((ip, 443), 3).close()
            ok = True
            break
        except OSError:
            pass
    for r in [] if ok else [r for r in routes() if r != "direct"]:
        u = urlsplit(r)
        try:
            socket.create_connection((u.hostname, u.port or 8080), 3).close()
            ok = True
            break
        except (OSError, ValueError):
            pass
    if not ok:
        got = []

        def ask():
            try:
                got.append(socket.getaddrinfo("www.gov.in", 443))
            except OSError:
                pass
        t = threading.Thread(target=ask, daemon=True)
        t.start()
        t.join(4)
        ok = bool(got)
    _net.update(time=time.time(), ok=ok)
    return ok


def outside(url):
    """The practice websites live on this computer and need no connection."""
    return (urlsplit(url).hostname or "") not in config.demo_hosts()


def room():
    """Evidence must never be cut off by a full disk."""
    free = shutil.disk_usage(config.DATA).free
    if free < 300_000_000:
        raise ValueError("Only %d MB are free on the disk. Free some space first." % (free // 1_000_000))


def stop(jid, who=None):
    """End one capture: a waiting one is taken off the list, a running one is closed at once."""
    j = store.one("SELECT * FROM jobs WHERE id=?", jid)
    if not j or j["status"] not in ("awaiting", "queued", "running"):
        raise ValueError("This capture has already ended.")
    if j["status"] == "running":
        _stopped.add(jid)
        with _run_lock:
            p = _running.get(jid)
        if p and p.poll() is None:
            _kill(p)
    else:
        store.update("jobs", jid, status="done", outcome="stopped", detail="Stopped by an officer.", finished=store.now())
    store.audit(j["case_id"], who, "capture_stopped", {"job": jid, "url": j["url"]})
    _wake.set()


def routes():
    return store.get_setting("routes", ["direct"])


def save_routes(items):
    out = []
    for r in items:
        r = r.strip()
        if not r:
            continue
        if r != "direct":
            u = urlsplit(r)
            try:
                ok = u.scheme in ("http", "socks5") and u.hostname and u.port
            except ValueError:
                ok = False
            if not ok:
                raise ValueError("Route '%s' must look like http://host:port or socks5://host:port." % r.split("@")[-1])
        if r not in out:
            out.append(r)
    if not out:
        raise ValueError("Keep at least one route. 'direct' uses this computer's own connection.")
    store.set_setting("routes", out[:20])


def check_url(url, scope):
    url = rules.refang((url or "").strip())
    if len(url) > 2000 or re.search(r"[\s\x00-\x1f\\]", url):
        raise ValueError("The address contains spaces or control characters.")
    try:
        u = urlsplit(url)
        host, _ = u.hostname, u.port
    except ValueError:
        raise ValueError("That is not a valid address.")
    if u.scheme.lower() not in ("http", "https"):
        raise ValueError("Only http:// and https:// addresses can be captured.")
    if u.username is not None or u.password is not None:
        raise ValueError("Addresses with an embedded user name or password are rejected.")
    if not host:
        raise ValueError("The address has no host name.")
    host = host.lower().rstrip(".")
    scope = [s.strip().lower().lstrip("*.").rstrip(".") for s in re.split(r"[,\s]+", scope or "") if s.strip()] or [host]
    if any("/" in s or ":" in s for s in scope if s != host):
        raise ValueError("Scope is a list of domains, for example: example.com, pay.example.com")
    if not any(host == s or host.endswith("." + s) for s in scope):
        raise ValueError("%s is outside the approved scope (%s)." % (host, ", ".join(scope)))
    return url, scope


def request(case_id, url, purpose, scope, who, pages=0, quick=False):
    room()
    case = store.one("SELECT * FROM cases WHERE id=?", case_id)
    url, scope = check_url(url, scope)
    who, purpose = (who or "").strip() or case["analyst"], (purpose or "").strip() or case["purpose"]
    if store.one("SELECT id FROM jobs WHERE case_id=? AND url=? AND status IN ('awaiting','queued','running')", case_id, url):
        raise ValueError("This address is already waiting in the queue.")
    jid = store.run("INSERT INTO jobs(case_id,url,purpose,scope,requested_by,status,created,pages,engine) VALUES(?,?,?,?,?,?,?,?,?)",
                    case_id, url, purpose, json.dumps(scope), who, "awaiting", store.now(), max(0, min(80, int(pages or 0))), "quick" if quick else "")
    store.audit(case_id, who, "capture_requested", {"job": jid, "url": url, "scope": scope, "purpose": purpose})
    return jid


def screen():
    """Can this computer show a browser window?"""
    if os.name != "nt" and sys.platform != "darwin" and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        raise ValueError("This computer has no screen. Solution: start the app on a computer with a screen, then open the window there.")
    if not any(config.BROWSERS.glob("chromium-*/INSTALLATION_COMPLETE")):
        raise ValueError("The browser with a window is not installed. Solution: run the installer again.")


def window(jid, who):
    """Open the page again in a visible browser, so that a person answers the bot check. The capture then goes on as usual."""
    j = store.one("SELECT * FROM jobs WHERE id=?", jid)
    if not j or j["status"] != "done" or j["outcome"] not in ("captcha", "access_denied"):
        raise ValueError("Only a page with a bot check can be opened in a window.")
    screen()
    n = request(j["case_id"], j["url"], j["purpose"], ",".join(json.loads(j["scope"])), who)
    store.update("jobs", n, window=1)
    decide(n, True, who)
    return n


def decide(jid, approve, who):
    j = store.one("SELECT * FROM jobs WHERE id=?", jid)
    if not j or j["status"] != "awaiting":
        raise ValueError("This request is no longer waiting for approval.")
    who = (who or "").strip()
    if not who:
        raise ValueError("Enter the name of the person who decides.")
    store.update("jobs", jid, status="queued" if approve else "rejected", approved_by=who)
    store.audit(j["case_id"], who, "capture_approved" if approve else "capture_rejected", {"job": jid, "url": j["url"]})
    _wake.set()


def resume():
    """After a restart: a capture that was cut off starts again by itself. One that was cut off again and again stops, it may be the cause."""
    for j in store.rows("SELECT * FROM jobs WHERE status='running'"):
        if j["window"] or j["restarts"] >= AGAIN:
            store.update("jobs", j["id"], status="done", outcome="interrupted", detail="The app stopped during this capture. Request it again.", finished=store.now())
        else:
            store.update("jobs", j["id"], status="queued", restarts=j["restarts"] + 1)
            store.audit(j["case_id"], "system", "capture_resumed", {"job": j["id"], "url": j["url"]})
    store.run("UPDATE sources SET status='failed' WHERE status='processing' AND kind='capture'")


def start():
    resume()
    threading.Thread(target=_loop, daemon=True).start()


def _loop():
    futures = {}
    with ThreadPoolExecutor(max_workers=CAPTURE_WORKERS, thread_name_prefix="capture") as pool:
        while True:
            try:
                for jid, (_, future) in list(futures.items()):
                    if future.done():
                        try:
                            future.result()
                        finally:
                            futures.pop(jid, None)
                wait = 5
                active_sites = {site for site, _ in futures.values()}
                slots = CAPTURE_WORKERS - len(futures)
                if slots:
                    for j in store.rows("SELECT * FROM jobs WHERE status='queued' ORDER BY id"):
                        if outside(j["url"]) and not connected():
                            if j["detail"] != NO_LINE:
                                store.update("jobs", j["id"], detail=NO_LINE)
                            continue
                        site = rules.registrable(urlsplit(j["url"]).hostname)
                        if site in active_sites:
                            continue  # keep the per-site gap even with multiple workers
                        gap = _last.get(site, 0) + SITE_GAP - time.time()
                        if gap > 0:
                            wait = min(wait, gap)
                            continue
                        if not store.change("UPDATE jobs SET status='running', detail='' WHERE id=? AND status='queued'", j["id"]):
                            continue
                        with _run_lock:
                            _running[j["id"]] = None
                        futures[j["id"]] = (site, pool.submit(_work, j, site))
                        active_sites.add(site)
                        slots -= 1
                        if not slots:
                            break
            except Exception as e:
                print("queue:", e, flush=True)
            _wake.wait(.5 if futures else wait)
            _wake.clear()


def _set_proc(jid, proc):
    with _run_lock:
        _running[jid] = proc
        stopped = jid in _stopped
    if stopped and proc and proc.poll() is None:
        _kill(proc)


def _work(j, site):
    try:
        _run(j)
    except Offline:
        live.say("job:%d" % j["id"], "again", NO_LINE, "warn")
        store.update("jobs", j["id"], status="queued", detail=NO_LINE, attempts=[])
        store.audit(j["case_id"], "system", "capture_paused_no_connection", {"job": j["id"], "url": j["url"]})
    except Stopped:
        store.update("jobs", j["id"], status="done", outcome="stopped", detail="Stopped by an officer.", finished=store.now())
    except Exception as e:
        store.update("jobs", j["id"], status="done", outcome="error", detail=str(e), finished=store.now())
        store.audit(j["case_id"], "system", "capture_error", {"job": j["id"], "error": str(e)})
    finally:
        with _run_lock:
            _running.pop(j["id"], None)
            _stopped.discard(j["id"])
            _last[site] = time.time()
        _wake.set()


def _kill(p):
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
    else:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


BROWSER = threading.BoundedSemaphore(CAPTURE_WORKERS)  # cap capture and monitoring browsers together


def browse(job, hold=None, stop=lambda: False, note=None):
    """Open one page in the locked browser. hold receives the process so that a caller can end it, note each line of progress."""
    while not BROWSER.acquire(timeout=.5):
        if stop():
            raise RuntimeError("Stopped")
    try:
        _browser(job, hold, note)
    finally:
        BROWSER.release()


def _browser(job, hold=None, note=None):
    flags = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    env = config.worker_env()
    if job.get("window"):
        env.update({k: os.environ[k] for k in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR") if k in os.environ})
    if os.environ.get("PATROL_NO_SANDBOX"):
        env["PATROL_NO_SANDBOX"] = "1"
    p = subprocess.Popen([config.worker_python(), "-m", "app.workers.capture"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, encoding="utf-8", errors="replace", cwd=config.ROOT, env=env, **flags)
    if hold:
        hold(p)
    last, err = {}, []

    def listen():
        for line in p.stdout:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if isinstance(r, dict) and isinstance(r.get("live"), dict):
                if note:
                    note(r["live"])
            elif isinstance(r, dict):
                last.update(r)
    readers = [threading.Thread(target=listen, daemon=True), threading.Thread(target=lambda: err.append(p.stderr.read()), daemon=True)]
    for t in readers:
        t.start()
    late = False
    try:
        p.stdin.write(json.dumps(job))
        p.stdin.close()
        p.wait(HARD_TIMEOUT + 9 * (job.get("pages") or 0) + (WINDOW_TIME if job.get("window") else 0))
    except subprocess.TimeoutExpired:
        late = True
    except OSError:  # the process ended before it read its task; the reason is in its output
        pass
    _kill(p)  # nothing of the browser may survive the job
    p.wait()
    for t in readers:
        t.join(10)
    if late:
        raise TimeoutError
    r = last
    if "ok" not in r:
        raise RuntimeError("The capture process stopped unexpectedly. " + "".join(err).strip()[-300:])
    if not r["ok"]:
        raise RuntimeError(r["error"])


def receive(stage):
    """Recompute every hash on receipt. Returns ({name: sha}, problems)."""
    listed = json.loads((stage / "manifest.json").read_text(encoding="utf-8"))["files"]
    bad, good = [], {}
    for name, info in listed.items():
        if not re.fullmatch(r"(?:(?:resources|pages|clone)/)?[\w.-]{1,90}", name) or ".." in name.split("/"):
            bad.append(name)
        elif not (stage / name).is_file() or store.sha256_file(stage / name) != info["sha256"]:
            bad.append(name)
        else:
            good[name] = info["sha256"]
    extra = {p.relative_to(stage).as_posix() for p in stage.rglob("*") if p.is_file()} - set(listed) - {"manifest.json"}
    return good, bad + sorted(extra)


def _pic(e):
    """Only what the live view knows, so that nothing else can come out of the browser process."""
    return {k: e[k] for k in ("pic", "sha256") if isinstance(e.get(k), str) and re.fullmatch(r"(?:pages/)?[\w.-]{1,80}", e[k])}


def _run(j, ready=None):
    """ready: a page folder that was already fetched by monitoring; it is checked and stored the same way."""
    case_id, attempts, pool, on = j["case_id"], [], routes(), plans.switches()
    folder, key = store.date_time_id(), "job:%d" % j["id"]
    dest = store.case_dir(case_id) / "captures" / folder
    with _run_lock:
        first = _turn[0]
        _turn[0] += 1
    rec, good, final, copies, plan = None, {}, None, [], []
    live.clear(key)
    small = {"obscura": str(obscura.program()), "obscura_version": obscura.VERSION, "pages": 5} if obscura.ready() and not ready and not j.get("window") else None
    few = {"pages": j.get("pages") or 0, "alone": False}  # after a page that was too heavy the next try opens fewer pages

    def halt():
        if j["id"] in _stopped:
            shutil.rmtree(dest, ignore_errors=True)  # an unfinished page is no evidence
            raise Stopped

    def line():
        """After a failure: was it the website, or this computer?"""
        if not ready and outside(j["url"]) and not connected(True):
            shutil.rmtree(dest, ignore_errors=True)
            raise Offline

    def pause(seconds):
        end = time.time() + seconds
        while time.time() < end:
            halt()
            time.sleep(min(.5, max(0, end - time.time())))

    def fetch(sub, url, route, seconds, scope=None, **more):
        """Open one page, check every hash on receipt and move the files into the case. Returns (outcome, record)."""
        stage = ready or config.STAGING / uuid.uuid4().hex
        live.place(key, stage)
        try:
            ready or browse({"url": url, "scope": scope or json.loads(j["scope"]), "out": str(stage), "route": route, "demo_hosts": config.demo_hosts(), "timeout": seconds, "window": bool(j.get("window")), "second_dns": on["dns"], **{"pages": few["pages"], "alone": few["alone"], **more}},
                            hold=lambda p: _set_proc(j["id"], p), stop=lambda: j["id"] in _stopped,
                            note=lambda e: live.say(key, str(e.get("stage"))[:20], ("Older copy: " if more.get("archive") else "") + str(e.get("text")), str(e.get("state") or "ok")[:10], **_pic(e)))
            ok_files, bad = receive(stage)
            if bad:
                shutil.move(str(stage), str(store.case_dir(case_id) / "quarantine" / (folder + "_" + sub)))
                store.audit(case_id, "system", "capture_quarantined", {"job": j["id"], "files": bad})
                live.say(key, "check", "Quarantined, the hashes of %d files differ" % len(bad), "bad")
                return {"outcome": "hash_mismatch", "detail": "Quarantined, hashes differ: " + ", ".join(bad[:5])}, None
            (stage / "manifest.json").unlink()
            to = dest / sub
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(stage), str(to))
            live.place(key, to)
            good.update({sub + "/" + k: v for k, v in ok_files.items()})
            live.say(key, "check", "%d files received, every SHA-256 is equal" % len(ok_files))
            r = json.loads((to / "capture.json").read_text(encoding="utf-8"))
            return {"outcome": r["outcome"], "detail": r["detail"], "http_status": r["http_status"]}, r
        except TimeoutError:
            live.say(key, "result", "The browser was stopped after %d seconds" % (HARD_TIMEOUT + 9 * few["pages"]), "bad")
            return {"outcome": "timeout", "detail": "The browser was stopped after %d seconds." % (HARD_TIMEOUT + 9 * few["pages"])}, None
        except RuntimeError as e:
            halt()
            line()
            if not re.search(r"crashed|TargetClosed", str(e)):
                raise
            live.say(key, "result", "The page made the browser stop", "bad")
            return {"outcome": "page_unavailable", "detail": "The page made the browser stop. It may be too heavy for this computer."}, None
        finally:
            shutil.rmtree(stage, ignore_errors=True)

    def attempt(url, n, why, with_small=False):
        nonlocal rec, final
        halt()
        route = pool[(first + n) % len(pool)]
        label = route if route == "direct" else "%s://%s" % (urlsplit(route).scheme, route.split("@")[-1].split("//")[-1])
        started = store.now()
        got, r = fetch("attempt_%d" % (n + 1), url, route, min(60, PAGE_TIMEOUT + 15 * n), **(small if with_small else {}))
        if with_small:
            pass
        elif got["outcome"] == "timeout" and not r or "made the browser stop" in got["detail"]:
            few.update(pages=few["pages"] // 2 if few["pages"] > 10 else 0, alone=few["pages"] <= 10)
        halt()
        if got["outcome"] in NET_FAILED:
            line()
        att = {"n": n + 1, "route": label, "started": started, **({"url": url} if url != j["url"] else {}), **({"why": why} if why else {}), **({"browser": "Obscura"} if with_small else {}), **got}
        if r and (url == j["url"] or got["outcome"] in ("ok", "partial")):  # another form of the address counts only when it opens
            rec, final = r, "attempt_%d" % (n + 1)
        attempts.append(att)
        store.update("jobs", j["id"], attempts=attempts)
        return att

    def second():
        """The small browser. Whatever goes wrong with it ends here, Chromium then takes its turn."""
        try:
            return attempt(j["url"], n, "Quick capture" if j.get("engine") == "quick" else "Chromium did not finish, the small browser tries", True)
        except (RuntimeError, OSError, ValueError) as e:
            live.say(key, "again", "Obscura could not open the page: %s" % str(e)[:160], "warn")
            return None

    n, times, att, hung = 0, tuning.plan("capture")[0], None, False
    if j.get("engine") == "quick" and small:
        att = second()
        if att and att["outcome"] not in ("ok", "partial", "login_required"):
            live.say(key, "again", "Not opened by the quick browser, now with Chromium", "busy")
            att = None
        n += att is None
    quick = att is not None
    if att is None:
        att = attempt(j["url"], n, "The quick browser did not open it" if n else "")
        hung = att["outcome"] == "timeout" and "browser was stopped" in att["detail"] or "made the browser stop" in att["detail"]
        if hung and small and on["obscura"]:
            n += 1
            live.say(key, "again", "Chromium did not finish, the small browser Obscura tries", "busy")
            other = second()
            if other and other["outcome"] in ("ok", "partial", "login_required"):
                att, quick = other, True
    while not ready and not quick and n < times and (why := plans.again(att, pool, n + 1)):
        n += 1
        wait = max(tuning.wait("capture", n), plans.pause_asked((rec or {}).get("response_headers")))
        live.say(key, "again", "%s. Attempt %d of at most %d in %d seconds" % (why, n + 1, times + 1, wait), "busy")
        pause(wait)
        att = attempt(j["url"], n, why)
    if not ready and on["forms"]:
        for url, how in plans.other_forms(j["url"], att):
            n += 1
            live.say(key, "again", "Trying the address %s" % how, "busy")
            other = attempt(url, n, "Address " + how)
            if other["outcome"] in ("ok", "partial"):
                att = other
                break
    last = att
    if not ready and rec and not j.get("window") and on["archive"] and plans.wants_copy(rec["outcome"]):
        copies = _older(j, fetch, key)
    if rec is None:
        store.update("jobs", j["id"], status="done", outcome=last["outcome"], detail=last["detail"], finished=store.now())
        store.audit(case_id, "system", "capture_finished", {"job": j["id"], "url": j["url"], "outcome": last["outcome"]})
        return
    sid = pipeline.new_source(case_id, j["url"], "capture", "captures", "any", "rules", dest)
    sha = good[final + "/screenshot.png"] if final + "/screenshot.png" in good else good[final + "/capture.json"]
    live.say(key, "check", "Encrypting and signing %d files" % len(good), "busy")
    err = pipeline.seal(case_id, sid, [(k, dest / k, h) for k, h in good.items()])
    live.say(key, "ocr", "Reading the text in the screenshot", "busy")
    ocr = _analyse(case_id, sid, dest / final, rec, sha, good, err, j["id"], [(c, dest / c["folder"]) for c in copies if c.get("folder")])
    live.say(key, "ocr", ocr)
    store.update("sources", sid, sha256=sha, size=sum((dest / k).stat().st_size for k in good), status="processed", checks=[
        {"check": "Transfer", "result": "pass", "detail": "%d files, every SHA-256 recomputed on receipt and equal" % len(good)},
        {"check": "Encrypted original", "result": "warn" if err else "pass", "detail": err or "AES-256-GCM copy with signed hash list"},
        {"check": "Screenshot text (OCR)", "result": "info", "detail": ocr}])
    store.update("jobs", j["id"], status="done", outcome=rec["outcome"], detail=rec["detail"], folder=folder + "/" + final, source_id=sid, copies=copies, finished=store.now())
    store.audit(case_id, "system", "capture_finished", {"job": j["id"], "url": j["url"], "outcome": rec["outcome"], "attempts": len(attempts), "archived_copies": [c.get("address") for c in copies if c.get("folder")], "files": len(good), "screenshot_sha256": good.get(final + "/screenshot.png")})


def _older(j, fetch, key):
    """The page could not be seen today: look for a public copy of an earlier day. Up to three, until one shows a real page."""
    live.say(key, "archive", "Looking for an older copy in the Internet Archive, then in Arquivo.pt", "busy")
    try:
        found, note = archive.find(j["url"])
    except Exception as e:
        found, note = [], "The archive did not answer: %s" % str(e)[:200]
    if not found:
        live.say(key, "archive", note, "warn")
        return [{"state": note}]
    tried = []
    for n, c in enumerate(found[:3], 1):
        host = urlsplit(c["open"]).hostname
        live.say(key, "archive", "Opening the copy of %s" % c["time"], "busy")
        try:
            got, r = fetch("archived_%d" % n, c["open"], "direct", 60, scope=[host], quick=True, archive=True)
        except RuntimeError as e:
            tried.append("%s: %s" % (c["time"], str(e)[:120]))
            continue
        m = re.search(r"/(?:web|replay)/(\d{14})", (r or {}).get("final_url") or "")
        if not r or got["outcome"] not in ("ok", "partial") or not m:
            tried.append("%s: %s" % (c["time"], got["detail"]))
            continue
        t = m[1]  # the archive may answer with the nearest day it has
        when = "%s-%s-%s %s:%s UTC" % (t[:4], t[4:6], t[6:8], t[8:10], t[10:12])
        live.say(key, "archive", "Older copy of %s saved. It is not the page of today" % when)
        return [{"folder": "archived_%d" % n, "time": when, "address": c["original"], "open": r["final_url"], "title": r.get("title"), "front": c["front"], "state": "Saved", "skipped": tried}]
    live.say(key, "archive", "No copy shows the page", "warn")
    return [{"state": "The archive has copies, but none shows the page", "skipped": tried}]


def _analyse(case_id, sid, d, rec, sha, good, err, jid, copies=()):
    """Offline review of the verified copy: identifiers in the text, the links and (by OCR) the screenshot."""
    ents, seen = [], set()

    def scan(tbl, i, text, header=None):
        for e in rules.extract(text, header)[0]:
            if (e["type"], e["value"]) not in seen:
                seen.add((e["type"], e["value"]))
                if tbl == "screenshot OCR":
                    e = {**e, "confidence": min(e["confidence"], .6), "note": "read by OCR, compare with the screenshot"}
                ents.append({"tbl": tbl, "row": 1, "col": "line %d" % i, "origin": "rule", **e})
    scan("address", 1, rec["final_url"] or rec["requested_url"])
    t = d / "text.txt"
    if t.exists():
        for i, line in enumerate(t.read_text(encoding="utf-8").splitlines(), 1):
            scan("page text", i, line)
    for x in [*rec.get("linked_pages", []), *([rec["phone_view"]] if rec.get("phone_view") else [])]:
        for i, line in enumerate((d / x["text"]).read_text(encoding="utf-8").splitlines() if x.get("text") else [], 1):
            scan("linked page: " + x["label"] if x.get("label") else "phone view", i, line)
    for i, c in enumerate(rec["analysis"]["contacts"], 1):
        if (c["type"], c["value"]) not in seen:
            seen.add((c["type"], c["value"]))
            ents.append({"tbl": "links", "row": 1, "col": "contact %d" % i, "origin": "rule", "type": c["type"], "value": c["value"], "raw": c["value"], "confidence": .95, "note": "from a link"})
    for c, f in copies:  # what an older copy shows is a lead of that day
        n = len(ents)
        for i, line in enumerate((f / "text.txt").read_text(encoding="utf-8").splitlines() if (f / "text.txt").exists() else [], 1):
            scan("archived copy of " + c["time"][:10], i, line)
        for e in ents[n:]:
            e.update(confidence=min(e["confidence"], .7), note="only in the archived copy of " + c["time"][:10])
    note = "No screenshot"
    if (d / "screenshot.png").exists():
        try:
            tabs = pipeline.worker_json("readers", [d / "screenshot.png", "png"], timeout=150)["tables"]
            (store.case_dir(case_id) / "results" / ("ocr_job_%d.json" % jid)).write_text(json.dumps("\n".join(r[0] for r in tabs[0]["rows"]), ensure_ascii=False), encoding="utf-8")
            before = len(ents)
            for i, r in zip(tabs[0]["row_numbers"], tabs[0]["rows"]):
                scan("screenshot OCR", i, r[0])
            note = "%d text lines read, %d identifiers that are not in the page text" % (len(tabs[0]["rows"]), len(ents) - before)
        except RuntimeError as e:
            note = str(e)
    warn = [{"code": "NOT_SEALED", "message": err}] if err else []
    pipeline.save_results(case_id, sid, rec["requested_url"], ents, [], {"ok": True, "errors": [], "warnings": warn, "tables": []},
                          {"rule_entities": len(ents), "model_entities": 0, "remarks": 0, "outcome": rec["outcome"]})
    return note
