"""Paths and shared settings. Standard library only: the app must start before Setup has run."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("PATROL_DATA", ROOT / "data")).resolve()
CASES = DATA / "cases"
STAGING = DATA / "staging"
KEYS = DATA / "keys"
VENV = Path(os.environ.get("PATROL_VENV", ROOT / ".venv")).resolve()
BROWSERS = VENV / "browsers"

MAX_UPLOAD = 50 * 1024 * 1024
CASE_FOLDERS = ["data", "screenshots", "files", "collections", "captures", "results", "quarantine", "vault", "notices", "outputs", "logs"]
IMPORT_FOLDERS = ["data", "screenshots", "files", "collections"]


def venv_python():
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def worker_python():
    p = venv_python()
    return str(p) if p.exists() else sys.executable


def worker_env():
    """Environment for child processes: only what they need, never the parent's secrets."""
    keep = ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA",
            "LANG", "LC_ALL", "PROGRAMFILES", "PROGRAMDATA", "HTTPS_PROXY", "HTTP_PROXY", "PIP_INDEX_URL")
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    tmp = DATA / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    env.update(TMPDIR=str(tmp), TEMP=str(tmp), TMP=str(tmp), PYTHONIOENCODING="utf-8", PYTHONUTF8="1",
               PLAYWRIGHT_BROWSERS_PATH=str(BROWSERS), PATROL_PARENT=str(os.getpid()))
    return env


def demo_hosts():
    """{'host': ('127.0.0.1', port)} - filled only by `run.py --demo`; the outbound proxy trusts nothing else."""
    out = {}
    for part in os.environ.get("PATROL_DEMO_HOSTS", "").split(","):
        if "=" in part:
            host, addr = part.split("=", 1)
            ip, port = addr.rsplit(":", 1)
            out[host.lower()] = (ip, int(port))
    return out


def prepare():
    for d in (CASES, STAGING, KEYS, DATA / "tmp", DATA / "logs"):
        d.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        os.chmod(DATA, 0o700)
        os.chmod(KEYS, 0o700)
