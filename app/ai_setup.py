"""One click: look at the hardware, take a model that fits it, start it on this computer and link it to the app.

The program is llama.cpp (MIT), the models are Qwen (Apache 2.0). Both come from their own release pages, in fixed versions, and are
used only when their SHA-256 is the one written here. The model server listens on 127.0.0.1 only: nothing of a case leaves the computer.
"""
import hashlib
import os
import platform
import re
import shutil
import subprocess
import tarfile
import threading
import time
import urllib.error
import urllib.request
import zipfile

from . import config, llm, store

HOME = config.VENV / "ai"
PORT = 8137
BUILD = "b13642"
RELEASE = "https://github.com/ggml-org/llama.cpp/releases/download/%s/llama-%s-" % (BUILD, BUILD)
PROGRAMS = {  # (system, processor, uses a graphics card)
    ("nt", "x64", False): ("bin-win-cpu-x64.zip", "fc193cab4a3bc2b927936e15d541736d66e7b29946ce5e64304bf9ea42aaafb6"),
    ("nt", "x64", True): ("bin-win-vulkan-x64.zip", "bc28e0f0d391e16449a807cea6ff3ab49b036aaab85c621f5e629d81a30db3b8"),
    ("nt", "arm64", False): ("bin-win-cpu-arm64.zip", "df64853a7ca1f841040d35cbdc4699dadca43a4903bcc8e32f7ccec9131aafb3"),
    ("linux", "x64", False): ("bin-ubuntu-x64.tar.gz", "2facaca94bc20f10f734bfdc1d27b031cb1f9b1f7d07b996392d109edcd4e36a"),
    ("linux", "x64", True): ("bin-ubuntu-vulkan-x64.tar.gz", "67486149d89cde5212721e86f3fb8fa10a6f9355162f908f5e93db69fb76d1bc"),
    ("linux", "arm64", False): ("bin-ubuntu-arm64.tar.gz", "35a941c03ea8a9b1736fbb3bb6cc669c6f9da52897044ad142b559c432313a5a"),
    ("mac", "arm64", True): ("bin-macos-arm64.tar.gz", "cd5db71ee7df422755713c3d94a3efd8d4bc4c4f58b8ec16f9dc8df11273ebcc")}
HF = "https://huggingface.co/%s/resolve/%s/%s"
MODELS = [  # smallest first: name, repository, commit, file, bytes, sha256
    ("Qwen3 0.6B", "unsloth/Qwen3-0.6B-GGUF", "50968a44", "Qwen3-0.6B-Q4_K_M.gguf", 396705472, "ac2d97712095a558e31573f62f466a3f9d93990898b0ec79d7c974c1780d524a"),
    ("Qwen3 1.7B", "unsloth/Qwen3-1.7B-GGUF", "d7f544ee", "Qwen3-1.7B-Q4_K_M.gguf", 1107409472, "b139949c5bd74937ad8ed8c8cf3d9ffb1e99c866c823204dc42c0d91fa181897"),
    ("Qwen3.5 2B", "unsloth/Qwen3.5-2B-GGUF", "f6d5376b", "Qwen3.5-2B-Q4_K_M.gguf", 1280835840, "aaf42c8b7c3cab2bf3d69c355048d4a0ee9973d48f16c731c0520ee914699223"),
    ("Qwen3.5 4B", "unsloth/Qwen3.5-4B-GGUF", "e87f1764", "Qwen3.5-4B-Q4_K_M.gguf", 2740937888, "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4"),
    ("Qwen3 8B", "Qwen/Qwen3-8B-GGUF", "7c41481f", "Qwen3-8B-Q4_K_M.gguf", 5027783488, "d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785"),
    ("Qwen3.5 9B", "unsloth/Qwen3.5-9B-GGUF", "3885219b", "Qwen3.5-9B-Q4_K_M.gguf", 5680522464, "03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8")]
STATE = {"running": False, "steps": [], "ok": None, "done": 0, "total": 0, "error": "", "fix": ""}
_lock, _server = threading.Lock(), {}


# ---- the hardware ----

def _out(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=12, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def memory():
    """Total bytes of main memory."""
    if os.name == "nt":
        import ctypes

        class M(ctypes.Structure):
            _fields_ = [("n", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(k, ctypes.c_ulonglong) for k in ("total", "avail", "a", "b", "c", "d", "e")]
        m = M()
        m.n = ctypes.sizeof(M)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return m.total
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (ValueError, OSError):
        return 0


def hardware():
    sysname = "nt" if os.name == "nt" else "mac" if platform.system() == "Darwin" else "linux"
    cpu = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64" if platform.machine().lower() in ("amd64", "x86_64") else platform.machine().lower()
    card, vram = "", 0
    smi = shutil.which("nvidia-smi") or (os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32", "nvidia-smi.exe") if os.name == "nt" else "")
    m = re.search(r"^(.+?),\s*(\d+)", _out([smi, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"]), re.M) if smi else None
    if m:
        card, vram = m[1].strip(), int(m[2]) * 1024 ** 2
    elif sysname == "nt":  # the registry holds the full size, the older interface stops at 4 GB
        t = _out(["powershell", "-NoProfile", "-Command", r"Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}\0*' -ErrorAction SilentlyContinue | ForEach-Object { $_.DriverDesc + '|' + $_.'HardwareInformation.qwMemorySize' }"])
        for a, b in re.findall(r"^(.+)\|(\d+)\s*$", t, re.M):
            if int(b) > vram:
                card, vram = a.strip(), int(b)
    elif sysname == "linux":
        for p in config.Path("/sys/class/drm").glob("card*/device/mem_info_vram_total"):
            v = int(p.read_text() or 0)
            if v > vram:
                card, vram = "AMD graphics", v
    ram = memory()
    if sysname == "mac" and cpu == "arm64":
        card, vram = "Apple graphics", int(ram * .6)
    HOME.parent.mkdir(parents=True, exist_ok=True)
    return {"system": sysname, "cpu": cpu, "cores": os.cpu_count() or 1, "ram": ram, "card": card, "vram": vram, "disk": shutil.disk_usage(HOME.parent).free}


def pick(hw):
    """The largest model that fits, with room for the app and its browser. Returns (model index, uses the graphics card)."""
    gb = 1e9
    if hw["vram"] >= 3.6 * gb and (hw["system"], hw["cpu"], True) in PROGRAMS:
        fits = [i for i, m in enumerate(MODELS) if m[4] * 1.18 + 5e8 <= hw["vram"]]
        if fits:
            return fits[-1], True
    room = hw["ram"] - 2.6 * gb  # the system, the app and the capture browser
    fits = [i for i, m in enumerate(MODELS) if m[4] * 1.15 + 4e8 <= room]
    best = 3 if hw["cores"] >= 4 else 2  # a processor alone answers too slowly with the big ones
    return min(fits[-1] if fits else 0, best), False


def public():
    hw = hardware()
    i, card = pick(hw)
    known = store.get_setting("ai_auto", {})
    return {"hardware": hw, "choice": MODELS[i][0], "bytes": MODELS[i][4], "card": card, "possible": (hw["system"], hw["cpu"], card) in PROGRAMS, "models": [{"name": m[0], "bytes": m[4], "fits": n <= i} for n, m in enumerate(MODELS)],
            "state": STATE, "installed": known.get("name") if known and _paths(known)[1].exists() else None, "alive": alive()}


# ---- getting the files ----

class Stop(Exception):
    def __init__(self, error, fix):
        super().__init__(error)
        self.fix = fix


def _sha(p):
    x = hashlib.sha256()
    with open(p, "rb") as f:
        while b := f.read(1 << 20):
            x.update(b)
    return x.hexdigest()


def _get(url, to, sha, size=0):
    """Download with resume. The file counts only when its SHA-256 is right."""
    if to.exists() and _sha(to) == sha:
        return
    part = to.with_name(to.name + ".part")
    STATE.update(done=0, total=size)
    for n in range(6):
        have = part.stat().st_size if part.exists() else 0
        try:
            q = urllib.request.Request(url, headers={"User-Agent": "cyber-patrolling", **({"Range": "bytes=%d-" % have} if have else {})})
            with urllib.request.urlopen(q, timeout=40) as r, open(part, "ab" if r.status == 206 else "wb") as f:
                have = have if r.status == 206 else 0
                STATE.update(done=have, total=size or have + int(r.headers.get("Content-Length") or 0))
                while b := r.read(1 << 20):
                    if not STATE["running"]:
                        raise Stop("Stopped.", "Press the button again to go on where it stopped.")
                    f.write(b)
                    STATE["done"] += len(b)
            break
        except urllib.error.HTTPError as e:
            if e.code == 416:  # everything is there already
                break
            if n == 5 or e.code in (401, 403, 404):
                raise Stop("%s answered with code %d." % (url.split("/")[2], e.code), "Try again later, or choose another model.")
        except (OSError, urllib.error.URLError) as e:
            if n == 5:
                raise Stop("The download was cut off (%s)." % getattr(e, "reason", e), "Check the internet connection and press the button again. It goes on where it stopped.")
        time.sleep(2 + 3 * n)
    if _sha(part) != sha:
        part.unlink()
        raise Stop("The file that arrived is not the expected one, so it was deleted.", "Press the button again. If it stays, a filter in your network changes downloads.")
    part.replace(to)


def _unpack(a, to):
    shutil.rmtree(to, ignore_errors=True)
    if a.name.endswith(".zip"):
        with zipfile.ZipFile(a) as z:
            z.extractall(to)
    else:
        with tarfile.open(a) as t:
            t.extractall(to, filter="data")


def _paths(k):
    d = HOME / ("%s-%s" % (BUILD, "card" if k["card"] else "cpu"))
    exe = "llama-server.exe" if os.name == "nt" else "llama-server"
    return next(d.rglob(exe), d / exe) if d.exists() else d / exe, HOME / k["file"]


# ---- the server ----

def alive():
    try:
        return bool(llm.models("http://127.0.0.1:%d/v1" % PORT))
    except (OSError, ValueError, KeyError, TypeError):
        return False


def launch(k, wait=150):
    if alive():
        return True
    exe, model = _paths(k)
    if not exe.exists() or not model.exists():
        return False
    env = {a: b for a, b in config.worker_env().items() if a.upper() not in ("HTTP_PROXY", "HTTPS_PROXY")}
    if os.name != "nt":
        env["LD_LIBRARY_PATH"] = str(exe.parent)
    cmd = [str(exe), "-m", str(model), "--alias", k["name"], "--host", "127.0.0.1", "--port", str(PORT), "-c", "4096", "--parallel", "1", "--jinja", "--reasoning-budget", "0", "-t", str(max(1, min(12, (os.cpu_count() or 2) // 2 or 1)))]
    if k["card"]:
        cmd += ["-ngl", "99"]
    (config.DATA / "logs").mkdir(parents=True, exist_ok=True)
    with open(config.DATA / "logs" / "ai_server.log", "w", encoding="utf-8") as log:
        p = _server["p"] = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=log, env=env, cwd=exe.parent, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    end = time.time() + wait
    while time.time() < end and p.poll() is None:
        if alive():
            return True
        time.sleep(1)
    stop()
    return False


def stop():
    p = _server.pop("p", None)
    if p and p.poll() is None:
        p.terminate()
        try:
            p.wait(8)
        except subprocess.TimeoutExpired:
            p.kill()


def begin():
    """When the app starts: the model that was installed here runs again."""
    k = store.get_setting("ai_auto", {})
    if k:
        threading.Thread(target=launch, args=(k,), daemon=True).start()


# ---- the button ----

def start(want=None):
    with _lock:
        if STATE["running"]:
            return
        STATE.update(running=True, steps=[], ok=None, done=0, total=0, error="", fix="")
    threading.Thread(target=_go, args=(want,), daemon=True).start()


def cancel():
    STATE["running"] = False


def remove():
    if STATE["running"]:
        raise ValueError("The set-up is running. Stop it first.")
    stop()
    STATE.update(steps=[], ok=None, error="", fix="")
    shutil.rmtree(HOME, ignore_errors=True)
    if store.get_setting("ai_auto", {}):
        store.set_setting("ai_auto", {})
        store.set_setting("model", {**store.get_setting("model", llm.DEFAULTS), "local": llm.DEFAULTS["local"]})
    store.system_log("ai_removed", {})


def _go(want):
    def step(label, fn):
        if not STATE["running"]:
            raise Stop("Stopped.", "Press the button again to go on.")
        s = {"label": label, "state": "running", "detail": "", "seconds": 0}
        STATE["steps"].append(s)
        t = time.time()
        try:
            s["detail"], s["state"] = fn() or "", "ok"
        except Exception as e:
            s["detail"], s["state"] = str(e), "error"
            raise
        finally:
            s["seconds"] = round(time.time() - t, 1)
    k = {}

    def look():
        hw = hardware()
        i, k["card"] = pick(hw)
        if want is not None and want in [m[0] for m in MODELS]:
            i = [m[0] for m in MODELS].index(want)
            k["card"] = k["card"] and MODELS[i][4] * 1.18 + 5e8 <= hw["vram"]
        k.update(m=MODELS[i], hw=hw, name=MODELS[i][0], file=MODELS[i][3])
        return "%d processor cores, %.0f GB memory%s" % (hw["cores"], hw["ram"] / 1e9, ", %s with %.0f GB" % (hw["card"], hw["vram"] / 1e9) if hw["card"] else ", no graphics card for AI")

    def present():
        for p in llm.find():
            usable = [n for n in p["models"] if not re.search(r"(?i)embed|rerank|whisper|clip", n)]
            if usable and want is None and "%d/" % PORT not in p["url"] + "/":
                llm.save("local", p["url"], usable[0])
                k["linked"] = usable[0]
                return "%s runs already with %s. It is used" % (p["name"], usable[0])
        return "None yet, so one is installed"

    def program():
        key = (k["hw"]["system"], k["hw"]["cpu"], k["card"])
        if key not in PROGRAMS:
            raise Stop("There is no ready program for this kind of computer.", "Install Ollama from ollama.com, then press Search this computer.")
        need = k["m"][4] + 1e9
        have = (HOME / (k["m"][3])).stat().st_size if (HOME / k["m"][3]).exists() else 0
        if k["hw"]["disk"] + have < need:
            raise Stop("The drive has %.1f GB free, %.1f GB are needed." % (k["hw"]["disk"] / 1e9, need / 1e9), "Free some space, or choose a smaller model.")
        HOME.mkdir(parents=True, exist_ok=True)
        end, sha = PROGRAMS[key]
        a = HOME / ("%s-%s" % (BUILD, end))
        exe = _paths(k)[0]
        if not exe.exists():
            _get(RELEASE + end, a, sha)
            _unpack(a, HOME / ("%s-%s" % (BUILD, "card" if k["card"] else "cpu")))
            a.unlink()
        return "llama.cpp %s%s" % (BUILD, ", uses the graphics card" if k["card"] else "")

    def model():
        n, repo, commit, file, size, sha = k["m"]
        _get(HF % (repo, commit, file), HOME / file, sha, size)
        for p in HOME.glob("*.gguf"):  # one model at a time
            if p.name != file:
                p.unlink()
        return "%s, %.1f GB, SHA-256 checked" % (n, size / 1e9)

    def serve():
        stop()
        if launch(k):
            return "Listens on 127.0.0.1 only"
        if k["card"]:  # a driver without Vulkan: the processor does it
            k["card"] = False
            program()
            if launch(k):
                return "The graphics card could not be used, the processor does the work"
        raise Stop("The model did not start.", "Choose a smaller model. The reason stands in data/logs/ai_server.log.")

    def link():
        llm.save("local", "http://127.0.0.1:%d/v1" % PORT, k["name"])
        store.set_setting("ai_auto", {"name": k["name"], "file": k["file"], "card": k["card"]})
        return "The app uses it now, and starts it by itself"

    def check():
        r = llm.test("local")
        return "Answered in %.1f s, found %s" % (r["seconds"], ", ".join(x["value"] for x in r["found"]) or "nothing in the test sentence")
    try:
        step("Hardware", look)
        step("Models on this computer", present)
        if not k.get("linked"):
            step("Program", program)
            step("Model %s" % k["m"][0], model)
            step("Start", serve)
            step("Link with the app", link)
        step("Test", check)
        STATE.update(running=False, ok=True)
        store.system_log("ai_installed", {"model": k.get("linked") or k.get("name")})
    except Exception as e:
        STATE.update(running=False, ok=False, error=str(e), fix=getattr(e, "fix", "") or "Press the button again.")
