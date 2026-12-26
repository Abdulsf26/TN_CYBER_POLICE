"""A worker never outlives the app: when the app is closed, killed or crashes, the worker and its browser end within two seconds."""
import os
import signal
import subprocess
import threading
import time


def _windows(pid):
    import ctypes
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    h = k.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE: only waiting for its end
    if h and k.WaitForSingleObject(h, 0xFFFFFFFF) == 0:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(os.getpid())], capture_output=True)


def _others(parent):
    while os.getppid() == parent:
        time.sleep(1)
    try:
        if os.getpgrp() == os.getpid():
            os.killpg(os.getpid(), signal.SIGKILL)
    finally:
        os._exit(1)


def start():
    pid = int(os.environ.get("PATROL_PARENT") or 0)
    if pid:
        threading.Thread(target=_windows if os.name == "nt" else _others, args=(pid,), daemon=True).start()
