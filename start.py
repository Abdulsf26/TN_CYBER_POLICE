"""Start CYBER PATROL with the choices made in setup. Opens setup first when it was never finished."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if len(sys.argv) == 1 and (os.name == "nt" or sys.platform == "darwin" or os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
    try:
        import tkinter  # noqa: F401
        from install import launch
        launch()  # the control panel, with START, STOP and the link
        sys.exit(0)
    except ImportError:
        pass
try:
    o = json.loads((ROOT / "data" / "install.json").read_text(encoding="utf-8"))
except (OSError, ValueError):
    sys.exit(subprocess.call([sys.executable, str(ROOT / "install.py")], cwd=ROOT))
sys.exit(subprocess.call([sys.executable, str(ROOT / "run.py"), "--port", str(o.get("port", 8000))] + (["--demo"] if o.get("practice") else []) + sys.argv[1:], cwd=ROOT))
