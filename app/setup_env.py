"""SETUP BUTTON: install every dependency into the project's own .venv and report each step in plain words.

Nothing is installed system-wide. pip resolves the whole set first (dry run), so a conflict is reported before anything changes.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

from . import config, obscura

STATE = {"running": False, "steps": [], "ok": None, "finished": None}


def _load():
    """Show the last result after a restart: the report of the previous run is read back once, so the
    person does not have to run Setup again to see what happened. A run cut off by a restart is not running."""
    try:
        STATE.update(json.loads((config.DATA / "logs" / "setup_report.json").read_text(encoding="utf-8")))
        STATE["running"] = False
    except (OSError, ValueError):
        pass


_load()
LOCK = threading.Lock()
MODULES = ["openpyxl", "xlrd", "pymysql", "pg8000", "pymongo", "pytds", "OpenSSL", "oracledb", "certifi", "pypdf", "cryptography", "playwright", "dns", "docx", "PIL", "cv2"]
LAUNCH = ("from playwright.sync_api import sync_playwright as s\nwith s() as p:\n b=p.chromium.launch(chromium_sandbox=%s); g=b.new_page(); g.set_content('<p>ok</p>')\n"
          " assert g.inner_text('p')=='ok'; print(b.version); b.close()")

VERSION = re.compile(r"\b\d+\.\d+\.\d+\.\d+\b")  # the line Chromium prints once a page has really been read
SPEECH = "4a07d42b6904a06fa9c25aa27c8d29772fc19bb3"  # the exact version of the model that was tested


def ready():
    """What works right now, checked quickly from the file system."""
    site = next(iter(config.VENV.glob("lib/python*/site-packages")), config.VENV / "Lib" / "site-packages")
    return {"obscura": obscura.ready(), "packages": all((site / m).is_dir() for m in MODULES), "ocr": (site / "rapidocr").is_dir() and (site / "onnxruntime").is_dir(),
            "browser": config.BROWSERS.is_dir() and any(config.BROWSERS.glob("chromium*/INSTALLATION_COMPLETE"))}


def start(ocr=True, speech=True):
    with LOCK:
        if STATE["running"]:
            return
        STATE.update(running=True, steps=[], ok=None, finished=None)
    (config.DATA / "logs").mkdir(parents=True, exist_ok=True)  # a new installation has no data folder yet
    threading.Thread(target=_go, args=(ocr, speech), daemon=True).start()


class Stop(Exception):
    pass


class Warn(Exception):
    """A step that did not fail outright: Setup goes on, but the person is told what is limited."""
    pass


def _run(cmd, timeout):
    log = config.DATA / "logs" / "setup.log"
    with open(log, "a", encoding="utf-8") as f:
        f.write("\n$ %s\n" % " ".join(map(str, cmd)))
        try:
            r = subprocess.run(list(map(str, cmd)), env=config.worker_env(), cwd=config.ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding="utf-8", errors="replace", timeout=timeout)
        except subprocess.TimeoutExpired:
            f.write("timeout\n")
            return 1, "It did not finish in %d minutes. Check the internet connection and try again." % (timeout // 60)
        f.write(r.stdout)
    return r.returncode, r.stdout


def _reason(out):
    lines = [l.strip() for l in out.splitlines() if l.strip() and "notice" not in l and "%" not in l]
    hit = [l for l in lines if l.lower().startswith(("error", "[error", "e:")) or "conflict" in l.lower() or "ENOSPC" in l or "No space" in l]
    return " ".join((hit or lines[-3:])[:3])[:600] or "No details were given."


def _go(want_ocr=True, want_speech=True):
    steps = STATE["steps"]

    def step(label, fn, needed=True):
        s = {"label": label, "state": "running", "detail": "", "seconds": 0}
        steps.append(s)
        t = time.time()
        try:
            s["detail"], s["state"] = fn() or "", "ok"
        except Warn as w:
            s["detail"], s["state"] = str(w), "warn"
        except Exception as e:
            s["detail"], s["state"] = str(e), "error" if needed else "skipped"
            if needed:
                raise Stop
        finally:
            s["seconds"] = round(time.time() - t, 1)

    def do(cmd, timeout=900):
        code, out = _run(cmd, timeout)
        if code:
            raise RuntimeError(_reason(out))
        return out

    py = config.venv_python()

    def python():
        if not (3, 10) <= sys.version_info[:2] <= (3, 14):
            raise RuntimeError("Python %d.%d is not supported. Install Python 3.10 to 3.14 from python.org." % sys.version_info[:2])
        return "Python %d.%d.%d" % sys.version_info[:3]

    def disk():
        free = shutil.disk_usage(config.ROOT).free / 1e9
        if free < 2:
            raise RuntimeError("Only %.1f GB is free. Setup needs 2 GB on the drive that holds this project." % free)
        return "%.0f GB free" % free

    def venv():
        if py.exists() and _run([py, "-m", "pip", "--version"], 60)[0] == 0:
            return "Using the existing .venv"
        shutil.rmtree(config.VENV, ignore_errors=True)
        try:
            do([sys.executable, "-m", "venv", config.VENV], 300)
        except RuntimeError as e:
            raise RuntimeError("%s On Debian or Ubuntu run: sudo apt install python3-venv" % e)
        return "Created .venv inside the project; the system Python is untouched"

    def resolve(req):
        def f():
            do([py, "-m", "pip", "install", "--dry-run", "--only-binary", ":all:", "--disable-pip-version-check", "-r", config.ROOT / req], 600)
            return "All versions fit together"
        return f

    def install(req):
        def f():
            do([py, "-m", "pip", "install", "--only-binary", ":all:", "--disable-pip-version-check", "-r", config.ROOT / req], 1500)
            return "Installed from " + req
        return f

    def check():
        out = do([py, "-m", "pip", "check"], 120)
        do([py, "-c", "import " + ",".join(MODULES)], 120)
        return out.strip().splitlines()[-1] + " Every module loads."

    def browser():
        do([py, "-m", "playwright", "install", "chromium"], 1500)
        return "Installed inside .venv/browsers"

    def opened(out):
        """The browser prints its version only after a page was really read, so that line is the proof.
        Its exit code is no proof: Chromium sometimes crashes while closing, after the page was read."""
        hit = VERSION.search(out or "")
        return hit.group(0) if hit else ""

    def launch():
        out = ""
        for attempt in (1, 2):  # a browser that crashed while closing may well start on the second try
            code, out = _run([py, "-c", LAUNCH % True], 120)
            if opened(out):
                return "Chromium %s started with its sandbox on" % opened(out)
            if code == 0:
                break
        code, out2 = _run([py, "-c", LAUNCH % False], 120)
        if opened(out2):
            raise Warn("Chromium %s starts on this computer only with its sandbox off, so Full captures stay disabled for safety: only Quick captures and pages "
                       "read without a browser are possible. On Ubuntu this is usually the AppArmor limit on user namespaces, and an administrator can allow them. "
                       "See README, section 'Sandbox'." % opened(out2))
        raise RuntimeError("Chromium cannot start. " + ("Run once in a terminal: sudo .venv/bin/python -m playwright install-deps chromium. " if os.name != "nt" else "") + _reason(out2 or out))

    def ocr():
        resolve("requirements-ocr.txt")()
        install("requirements-ocr.txt")()
        do([py, "-m", "pip", "check"], 120)
        do([py, "-c", "import rapidocr, onnxruntime, PIL"], 180)
        return "Screenshot text can be read"

    def speech():
        resolve("requirements-speech.txt")()
        install("requirements-speech.txt")()
        do([py, "-c", "from huggingface_hub import snapshot_download as d; d('abishek-aiml/ada-stt-tamil-244m', revision=%r, local_dir=%r, allow_patterns=['*.json','model.bin','README.md'])" % (SPEECH, str(config.VENV / "speech" / "ada-stt-tamil-244m"))], 1500)
        do([py, "-c", "import faster_whisper, av"], 180)
        return "Spoken complaints can be written down in Tamil and English"

    try:
        step("Python version", python)
        step("Disk space", disk)
        step("Isolated environment", venv)
        step("Conflict check before installing", resolve("requirements.txt"))
        step("Install packages", install("requirements.txt"))
        step("Verify packages", check)
        step("Capture browser", browser)
        step("Test the browser", launch)
        if want_ocr:
            step("Screenshot text (OCR, optional)", ocr, needed=False)
        step("Quick browser Obscura (optional)", obscura.install, needed=False)
        if want_speech:
            step("Spoken complaints (optional)", speech, needed=False)
        ok = True
    except Stop:
        ok = False
    except Exception as e:
        steps.append({"label": "Setup", "state": "error", "detail": str(e), "seconds": 0})
        ok = False
    STATE.update(running=False, ok=ok, finished=time.time())
    (config.DATA / "logs").mkdir(parents=True, exist_ok=True)  # a report is written even when Setup was started without start()
    (config.DATA / "logs" / "setup_report.json").write_text(json.dumps(STATE, indent=1), encoding="utf-8")
