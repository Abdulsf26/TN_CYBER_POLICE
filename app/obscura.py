"""Obscura, a small second browser written in Rust (Apache 2.0, github.com/h4ckf0r0day/obscura). It opens a page in seconds and with little memory.

It is used for quick captures and when Chromium hangs on a page. Full evidence stays with Chromium: Obscura is an engine of its own and draws some
pages differently. The build without stealth is taken on purpose: the other one invents a computer that does not exist and leaves out trackers, and both
would make a record less true. Fixed version, used only when the SHA-256 is the one written here.
"""
import hashlib
import os
import platform
import shutil
import subprocess
import tarfile
import urllib.request
import zipfile

from . import config

VERSION = "0.2.9"
BASE = "https://github.com/h4ckf0r0day/obscura/releases/download/v%s/" % VERSION
FILES = {("nt", "x64"): ("obscura-x86_64-windows.zip", "3f0b770e5eee4aa2f3de8c0fff871cab47f5ec3c315312f7659b420acc9554e9"),
         ("linux", "x64"): ("obscura-x86_64-linux.tar.gz", "c96b3997f6a9993b113d3f680d4c0799583dace51bc6329803b34d9ec9c71b25"),
         ("linux", "arm64"): ("obscura-aarch64-linux.tar.gz", "ef709abd0ebe8f1c777c8bf6b143420a9469a4982e3426f3eb626adcf029a527"),
         ("mac", "x64"): ("obscura-x86_64-macos.tar.gz", "0d5a69b6a6cdecb3632df354962fe539f51640b8e0b8f79476a9134ceab817ef"),
         ("mac", "arm64"): ("obscura-aarch64-macos.tar.gz", "4b3dbc9326c935954c6e7f7f119d5e0919b7e9c8647e713f415b87bd036813ca")}
HOME = config.VENV / "obscura" / VERSION


def program():
    return HOME / ("obscura.exe" if os.name == "nt" else "obscura")


def ready():
    return program().is_file()


def install():
    if ready():
        return "Obscura %s is installed" % VERSION
    system = "nt" if os.name == "nt" else "mac" if platform.system() == "Darwin" else "linux"
    chip = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
    if (system, chip) not in FILES:
        raise RuntimeError("There is no Obscura for this processor. Captures use Chromium.")
    name, sha = FILES[system, chip]
    tmp = HOME.with_name(VERSION + ".part")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    try:
        h, pack = hashlib.sha256(), tmp / name
        with urllib.request.urlopen(urllib.request.Request(BASE + name, headers={"User-Agent": "cyber-patrolling"}), timeout=60) as r, open(pack, "wb") as f:
            while b := r.read(1 << 20):
                h.update(b)
                f.write(b)
        if h.hexdigest() != sha:
            raise RuntimeError("The file that arrived is not the expected one, so it was deleted.")
        with (zipfile.ZipFile(pack) if name.endswith(".zip") else tarfile.open(pack)) as a:
            a.extractall(tmp) if name.endswith(".zip") else a.extractall(tmp, filter="data")
        pack.unlink()
        exe = next((p for p in tmp.rglob(program().name) if p.is_file()), None)
        if not exe:
            raise RuntimeError("The program is not in the downloaded file.")
        seen = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=60).stdout.strip()
        if VERSION not in seen:
            raise RuntimeError("Obscura does not start on this computer.")
        shutil.rmtree(HOME, ignore_errors=True)
        HOME.mkdir(parents=True)
        for p in exe.parent.iterdir():
            if p.is_file() and "worker" not in p.name:  # the helper for many pages at once is not used
                shutil.copy2(p, HOME / p.name)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return "Obscura %s installed, SHA-256 checked" % VERSION
