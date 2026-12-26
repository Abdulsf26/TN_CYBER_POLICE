#!/usr/bin/env python3
"""Build windows/CyberPatrol-Setup.exe on any computer that has NSIS 3 with the amd64 stubs.

usage: python windows/build.py PYTHON_DIR RUNTIME_DLL_DIR [MAKENSIS]
PYTHON_DIR        unpacked cpython-3.12 x86_64-pc-windows-msvc-install_only_stripped of python-build-standalone
RUNTIME_DLL_DIR   msvcp140*.dll, vcruntime140*.dll, concrt140.dll of the package msvc-runtime
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT, VERSION = Path(__file__).resolve().parent.parent, "1.10.2"
py, dll, nsis = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3] if len(sys.argv) > 3 else "makensis"
with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    app = t / "app"
    app.mkdir()
    drop = shutil.ignore_patterns("__pycache__", "*.pyc")
    for d in ("app", "web", "demo"):
        shutil.copytree(ROOT / d, app / d, ignore=drop)
    for f in ("run.py", "start.py", "install.py", "control.py", "start.bat", "README.md", "NOTES.txt", "COMPLIANCE.md", "requirements.txt", "requirements-ocr.txt", "requirements-speech.txt"):
        shutil.copy(ROOT / f, app)
    shutil.copytree(py, t / "python", ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "test", "idlelib", "libs", "include", "turtledemo"))
    for f in [*dll.glob("msvcp140*.dll"), *dll.glob("vcruntime140*.dll"), dll / "concrt140.dll"]:
        shutil.copy(f, t / "python")
    from PIL import Image
    Image.open(ROOT / "app" / "defaults" / "installer.png").convert("RGB").resize((168, 314)).crop((2, 0, 166, 314)).save(t / "side.bmp")
    out = ROOT / "windows" / "CyberPatrol-Setup.exe"
    subprocess.run([nsis, "-V2", "-DSTAGE=%s" % t, "-DOUT=%s" % out, "-DVERSION=%s" % VERSION, str(ROOT / "windows" / "setup.nsi")], check=True)
    print(out, round(out.stat().st_size / 1e6, 1), "MB")
