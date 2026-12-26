"""What happens when something goes wrong in the middle: no connection, connection lost, stop, restart, two at once, full disk. Uses the practice websites. Run: python tests/check_interrupt.py"""
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ["PATROL_DATA"] = tempfile.mkdtemp(prefix="patrol_i_")
sys.path.insert(0, str(Path(__file__).parent.parent))
from demo import site  # noqa: E402

os.environ["PATROL_DEMO_HOSTS"] = site.start()
from app import graph, intake, intel, jobs, linkdb, refs, runs, store  # noqa: E402

store.init()
intake.prepare()
for part in (intel, linkdb, refs, graph):
    part.start()
bad = done = 0
real = {k: getattr(jobs, k) for k in ("connected", "outside", "browse")}
net = {"on": True}
jobs.connected = lambda fresh=False: net["on"]
jobs.outside = lambda url: True  # the practice websites play the part of the internet


def browse(job, **k):
    if not net["on"]:
        raise RuntimeError("net::ERR_INTERNET_DISCONNECTED")
    return real["browse"](job, **k)


jobs.browse = browse


def ok(name, right, seen=""):
    global bad, done
    done, bad = done + 1, bad + (not right)
    print(("PASS " if right else "FAIL ") + name, "" if right else seen, flush=True)


def until(fn, seconds=90):
    end = time.time() + seconds
    while time.time() < end:
        r = fn()
        if r:
            return r
        time.sleep(.2)
    return None


def job(i):
    return store.one("SELECT * FROM jobs WHERE id=?", i)


def ask(url):
    j = jobs.request(cid, url, "test", "", "t")
    jobs.decide(j, True, "t")
    return j


cid = store.create_case("Interrupt", "t", "p")
jobs.start()
net["on"] = False
j = ask("http://festive-megasale.test/")
ok("Without a connection a capture waits", bool(until(lambda: job(j)["detail"] == jobs.NO_LINE)) and job(j)["status"] == "queued", job(j))
time.sleep(1)
ok("It is not written down as a dead website", not job(j)["outcome"], job(j)["outcome"])
net["on"] = True
jobs._wake.set()
ok("It goes on by itself when the connection is back", bool(until(lambda: job(j)["outcome"] == "ok")), job(j))

calls = {"n": 0}


def breaks(job_, **k):
    calls["n"] += 1
    if calls["n"] == 1:
        net["on"] = False  # the connection breaks while the page loads
        raise RuntimeError("net::ERR_NETWORK_CHANGED")
    return real["browse"](job_, **k)


jobs.browse = breaks
j = ask("http://lucky-bet777.test/")
ok("Connection lost in the middle: back to the line", bool(until(lambda: job(j)["status"] == "queued" and job(j)["detail"] == jobs.NO_LINE)), job(j))
net["on"] = True
jobs._wake.set()
ok("Then a complete capture", bool(until(lambda: job(j)["outcome"] == "ok")), job(j))
folders = [p.name for p in (store.case_dir(cid) / "captures").iterdir()]
ok("No half capture is left among the evidence", len(folders) == 2, folders)
jobs.browse = browse

j = ask("http://lotus-trade.test/")
until(lambda: job(j)["status"] == "running" and jobs._running.get(j))
time.sleep(1.5)
t = time.time()
jobs.stop(j, "t")
ok("Stop closes the open browser at once", bool(until(lambda: job(j)["outcome"] == "stopped", 15)) and time.time() - t < 8, (job(j), time.time() - t))
ok("Nothing of the stopped page is kept", len(list((store.case_dir(cid) / "captures").iterdir())) == 2)
j = ask("http://lotus-trade.test/")
ok("The same website can be asked again after a stop", bool(until(lambda: job(j)["outcome"] == "ok")), job(j))

F = "Number,Date,Category,What was reported\nI1,20-12-2026,Fraud,Paid on http://sbi-kyc-update.test\nI2,20-12-2026,Fraud,Paid on http://incometax-refund-desk.test\nI3,20-12-2026,Fraud,Paid on http://quick-loan-desk.test\n"
import uuid  # noqa: E402
from app import config  # noqa: E402

p = config.STAGING / uuid.uuid4().hex
p.write_text(F)
c2 = intake.daily("i.csv", p, "", "t")["case"]
opt = {**{k: True for k, _ in runs.STAGES + runs.OUTPUTS if k not in ("refs", "monitor")}, "mode": "rules", "reuse": True}
runs.start()
r1 = runs.create([(c2, None)], opt, "t")["runs"][0]
try:
    runs.create([(c2, None)], opt, "t")
    ok("The same case cannot run twice at once", False)
except ValueError:
    ok("The same case cannot run twice at once", True)
run = lambda i: store.one("SELECT * FROM runs WHERE id=?", i)
until(lambda: store.one("SELECT 1 AS x FROM jobs WHERE case_id=? AND outcome='ok'", c2))
runs.cancel(r1)
ok("A run is stopped in the middle", bool(until(lambda: run(r1)["status"] == "cancelled", 20)), run(r1)["status"])
until(lambda: not store.one("SELECT 1 AS x FROM jobs WHERE case_id=? AND status IN ('queued','running')", c2), 15)
have = store.one("SELECT COUNT(*) AS n FROM jobs WHERE case_id=? AND outcome='ok'", c2)["n"]
r2 = runs.create([(c2, None)], opt, "t")["runs"][0]
ok("Continue finishes it", until(lambda: run(r2)["status"] not in ("queued", "running"), 240) and run(r2)["status"] == "done", run(r2)["steps"])
ok("Finished pages are used again, not opened twice", store.one("SELECT COUNT(*) AS n FROM jobs WHERE case_id=? AND outcome='ok'", c2)["n"] == 3 and have >= 1, have)

store.update("runs", r2, status="running", restarts=0, steps=[{**s, "state": "running" if s["key"] == "outputs" else s["state"]} for s in json.loads(run(r2)["steps"])])
runs.start()  # as after a power cut
ok("After a power cut a run goes on where it stopped", until(lambda: run(r2)["status"] == "done", 90), run(r2)["status"])

import signal  # noqa: E402
import subprocess  # noqa: E402

if os.name != "nt":  # the app is killed the hard way while a browser is open: nothing may stay behind
    code = "import os,sys,time;sys.path.insert(0,%r);from app import config;import subprocess;p=subprocess.Popen([config.worker_python(),'-m','app.workers.capture'],stdin=subprocess.PIPE,env=config.worker_env(),cwd=config.ROOT,start_new_session=True);print(p.pid,flush=True);time.sleep(60)" % str(config.ROOT)
    a = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    w = int(a.stdout.readline())
    time.sleep(2)
    a.send_signal(signal.SIGKILL)
    a.wait()
    gone = lambda: not Path("/proc/%d" % w).exists() or "Z" in Path("/proc/%d/stat" % w).read_text().split()[2]
    ok("A killed app leaves no browser behind", bool(until(gone, 6)))

keep = shutil.disk_usage
shutil.disk_usage = lambda p: type("U", (), {"free": 5_000_000})()
try:
    jobs.request(cid, "http://down-shop.test/", "t", "", "t")
    ok("A full disk is said before the work starts", False)
except ValueError as e:
    ok("A full disk is said before the work starts", "free" in str(e).lower())
shutil.disk_usage = keep

from app import fresh  # noqa: E402

fresh.clear()
ok("Clear leaves an empty app", not any(store.one("SELECT COUNT(*) AS n FROM %s" % t)["n"] for t in ("cases", "complaints", "sites", "jobs", "runs", "entities")) and not list(config.CASES.iterdir()))
print("%d of %d" % (done - bad, done))
shutil.rmtree(os.environ["PATROL_DATA"], ignore_errors=True)
os._exit(bool(bad))
