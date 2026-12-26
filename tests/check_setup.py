"""Quick check of the Setup button's browser step, without a browser and without network (a few seconds).

    python tests/check_setup.py

It shows what Setup does when Chromium closes badly, when the sandbox is missing, and when Chromium cannot start.
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["PATROL_DATA"] = tempfile.mkdtemp()
from app import setup_env  # noqa: E402

BAD, N = [], 0


def ok(what, good, seen=""):
    global N
    N += 1
    print("PASS " if good else "FAIL ", what, "" if good else "  <- %s" % (seen,))
    if not good:
        BAD.append(what)


V = "161.0.8219.4"
CRASH = "FATAL:sandbox_linux.cc: Operation not permitted"


def fake(sandbox, unsandbox):
    """Replace the real commands: sandbox and unsandbox say what each browser start returns."""
    def run(cmd, timeout=120):
        text = " ".join(map(str, cmd))
        if "chromium_sandbox=True" in text:
            return sandbox
        if "chromium_sandbox=False" in text:
            return unsandbox
        return 0, "ok"  # pip, the setup of the environment, Obscura
    return run


def report():
    import json
    return json.loads((setup_env.config.DATA / "logs" / "setup_report.json").read_text(encoding="utf-8"))


def step(label, state, detail=""):
    return next((s for s in report()["steps"] if s["label"] == label), {"state": "missing", "detail": detail})


setup_env.obscura.install = lambda: "Installed"


def go():
    """One whole Setup run, the way the button starts it (a fresh list of steps)."""
    setup_env.STATE.update(running=True, steps=[], ok=None, finished=None)
    setup_env._go(want_ocr=False, want_speech=False)
    return report()

# 1. A good start, with the sandbox on.
setup_env._run = fake((0, V + "\n"), (0, V + "\n"))
go()
b = step("Test the browser", "")
ok("a browser that starts cleanly is reported as started, with its sandbox on",
   b["state"] == "ok" and "started with its sandbox on" in b["detail"] and V in b["detail"], b)
ok("the names of the first steps are unchanged", [s["label"] for s in report()["steps"]][:3] ==
   ["Python version", "Disk space", "Isolated environment"], [s["label"] for s in report()["steps"]])
ok("the report is written at the end", report().get("ok") is True and report().get("finished"), report().get("ok"))

# 2. Chromium read the page, then crashed while closing: that is not a failure.
setup_env._run = fake((1, V + "\n"), (0, V + "\n"))
go()
b = step("Test the browser", "")
ok("a browser that crashes while closing, after the page was read, is not called a failure",
   b["state"] == "ok" and "started with its sandbox on" in b["detail"], b)

# 3. No sandbox on this computer: Setup goes on with a warning, and says what is limited.
setup_env._run = fake((1, CRASH + "\n"), (0, V + "\n"))
go()
b = step("Test the browser", "")
ok("a browser that runs only without its sandbox is a warning, not a stop", b["state"] == "warn", b)
ok("the warning says Full captures stay disabled", "Full captures stay disabled" in b["detail"], b["detail"])
ok("the warning points to the README", "README" in b["detail"] and "Sandbox" in b["detail"], b["detail"])
ok("Setup still ends as done", report().get("ok") is True, report().get("ok"))
ok("the steps after the browser are still run",
   step("Quick browser Obscura (optional)", "")["state"] == "ok", step("Quick browser Obscura (optional)", ""))

# 4. Two bad starts with the sandbox: Setup tries a second time before giving up on it.
tries = {"n": 0}


def counting(cmd, timeout=120):
    if "chromium_sandbox=True" in " ".join(map(str, cmd)):
        tries["n"] += 1
        return 1, CRASH + "\n"
    return 0, V + "\n"


setup_env._run = counting
go()
ok("a bad start with the sandbox is tried twice", tries["n"] == 2, tries["n"])

# 5. Chromium cannot start at all.
setup_env._run = fake((1, CRASH + "\n"), (1, "error while loading shared libraries: libnss3.so\n"))
go()
b = step("Test the browser", "")
ok("a browser that cannot start stops Setup", b["state"] == "error", b)
ok("the reason from the browser is shown", "libnss3" in b["detail"], b["detail"])
ok("Setup is not called done", report().get("ok") is False, report().get("ok"))

# 6. After a restart the page shows the last result instead of an empty list.
import importlib  # noqa: E402
setup_env.STATE.update(steps=[], ok=None, finished=None)
again = importlib.reload(setup_env)
ok("the last result is shown again after a restart",
   len(again.STATE["steps"]) > 0 and again.STATE["ok"] is False and again.STATE["running"] is False,
   (len(again.STATE["steps"]), again.STATE["ok"], again.STATE["running"]))

print("\n%d of %d checks passed." % (N - len(BAD), N))
if BAD:
    print("Failed: " + ", ".join(BAD))
sys.exit(1 if BAD else 0)
