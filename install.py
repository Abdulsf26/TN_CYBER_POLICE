#!/usr/bin/env python3
"""CYBER PATROL setup wizard: WELCOME, OPTIONS, INSTALL, FINISH. Standard library only.

It installs into this folder (.venv), nothing goes into the system. Without a screen or without tkinter it runs as text.
usage: python install.py [--text] [--yes]
"""
import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

if sys.version_info < (3, 10):
    sys.exit("PYTHON 3.10 OR NEWER IS NEEDED: https://www.python.org/downloads/")
ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
from app import config, setup_env  # noqa: E402

CHOICE = ROOT / "data" / "install.json"
RED, CREAM = "#790B13", "#FFF0DC"
STEPS = 8  # needed steps, the optional ones are added


def keep(o):
    """Remember the choices; start.bat and start.sh use them."""
    CHOICE.parent.mkdir(exist_ok=True)
    CHOICE.write_text(json.dumps(o, indent=1), encoding="utf-8")


def shortcut():
    desk = Path.home() / "Desktop"
    if os.name == "nt":
        q = lambda s: "'" + str(s).replace("'", "''") + "'"
        ps = "$d=[Environment]::GetFolderPath('Desktop');$s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'CYBER PATROL.lnk'));$s.TargetPath=%s;$s.Arguments=%s;$s.IconLocation=%s;$s.WorkingDirectory=%s;$s.Save()" % (q(w if (w := Path(sys.executable).with_name("pythonw.exe")).exists() else sys.executable), q('"%s"' % (ROOT / "control.py")), q(ROOT / "app" / "defaults" / "app.ico"), q(ROOT))
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, capture_output=True, timeout=30)
        return
    if sys.platform == "darwin":
        f = desk / "CYBER PATROL.command"
        f.write_text("#!/bin/sh\nexec %s\n" % shlex.quote(str(ROOT / "start.sh")))
    else:
        path = str(ROOT / "start.sh").replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace("`", "\\`").replace("%", "%%")
        body = '[Desktop Entry]\nType=Application\nName=CYBER PATROL\nExec=/bin/sh "%s"\nIcon=%s\nTerminal=true\n' % (path, ROOT / "web" / "tn-emblem.png")
        apps = Path.home() / ".local" / "share" / "applications"
        apps.mkdir(parents=True, exist_ok=True)
        (apps / "cyber-patrol.desktop").write_text(body, encoding="utf-8")
        if not desk.is_dir():
            return
        f = desk / "cyber-patrol.desktop"
        f.write_text(body, encoding="utf-8")
    f.chmod(0o755)


def launch():
    """Open the control panel, which starts the app and shows its link."""
    q = Path(sys.executable).with_name("pythonw.exe")
    subprocess.Popen([str(q if q.exists() else sys.executable), str(ROOT / "control.py"), "--start"], cwd=ROOT, **({} if os.name == "nt" else {"start_new_session": True}))


def as_text(yes):
    ask = lambda q, d=True: d if yes else (input("%s [%s] " % (q, "Y/n" if d else "y/N")).strip().lower() or ("y" if d else "n")).startswith("y")
    print("CYBER PATROL SETUP\nFOLDER: %s\n" % ROOT)
    o = {"ocr": ask("READ TEXT IN SCREENSHOTS?"), "speech": ask("SPOKEN COMPLAINTS (TAMIL, ENGLISH)?"), "practice": ask("PRACTICE WEBSITES AND ACCOUNTS?", False), "port": 8000}
    setup_env.start(o["ocr"], o["speech"])
    seen = {}
    while True:
        busy = setup_env.STATE["running"]
        for i, s in enumerate(list(setup_env.STATE["steps"])):
            if seen.get(i) != s["state"]:
                seen[i] = s["state"]
                print("%-8s %s%s" % (s["state"].upper(), s["label"].upper(), ": " + s["detail"] if s["detail"] else ""), flush=True)
        if not busy:
            break
        time.sleep(.3)
    if not setup_env.STATE["ok"]:
        return 1
    keep(o)
    print("\nREADY. START WITH: %s" % ("start.bat" if os.name == "nt" else "./start.sh"))
    return 0


class Wizard:
    def __init__(self, tk):
        from tkinter import ttk
        self.tk, self.ttk, self.page, self.busy = tk, ttk, 0, False
        w = self.w = tk.Tk()
        w.title("CYBER PATROL SETUP")
        w.configure(bg="white")
        w.resizable(False, False)
        w.protocol("WM_DELETE_WINDOW", self.cancel)
        names = set(w.tk.call("font", "families"))
        self.face = next((f for f in ("Segoe UI", "Helvetica Neue", "Noto Sans", "DejaVu Sans", "Liberation Sans") if f in names), "TkDefaultFont")
        self.photo = tk.PhotoImage(file=ROOT / "app" / "defaults" / "installer.png")
        self.logo = tk.PhotoImage(file=ROOT / "web" / "tn-emblem.png")
        k = max(1, round(self.logo.height() / 76))
        self.logo = self.logo.subsample(k)
        w.iconphoto(True, self.logo)
        tk.Label(w, image=self.photo, bd=0).grid(row=0, column=0, sticky="n")
        self.right = tk.Frame(w, bg="white", width=520, height=432, padx=30, pady=24)
        self.right.grid(row=0, column=1)
        self.right.pack_propagate(False)
        tk.Frame(w, bg="#C9C0B9", height=1).grid(row=1, columnspan=2, sticky="ew")
        bar = tk.Frame(w, bg="#F3EFEB", padx=16, pady=12)
        bar.grid(row=2, columnspan=2, sticky="ew")
        s = ttk.Style(w)
        s.theme_use("clam")
        s.configure("TButton", font=(self.face, 10, "bold"), padding=(16, 7), background="white", foreground="black", bordercolor="#6D625C")
        s.configure("Go.TButton", background=RED, foreground="white", bordercolor=RED)
        s.map("Go.TButton", background=[("disabled", "#CDBFBF"), ("active", "#5A070D")])
        s.configure("Red.Horizontal.TProgressbar", background=RED, troughcolor="#E6DFD9", bordercolor="#E6DFD9", lightcolor=RED, darkcolor=RED)
        s.configure("TCheckbutton", background="white", font=(self.face, 11), padding=(0, 5))
        s.map("TCheckbutton", background=[("active", "white")])
        self.no = ttk.Button(bar, text="CANCEL", command=self.cancel)
        self.no.pack(side="right", padx=(14, 0))
        self.next = ttk.Button(bar, text="NEXT", style="Go.TButton", command=lambda: self.go(1))
        self.next.pack(side="right")
        self.back = ttk.Button(bar, text="BACK", command=lambda: self.go(-1))
        self.back.pack(side="right", padx=8)
        w.bind("<Return>", lambda e: str(self.next["state"]) != "disabled" and self.go(1))
        w.bind("<Escape>", lambda e: self.cancel())
        old = {}
        try:
            old = json.loads(CHOICE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        self.v = {k: tk.BooleanVar(value=old.get(k, k != "practice")) for k in ("ocr", "speech", "practice", "icon", "open")}
        self.port = tk.StringVar(value=str(old.get("port", 8000)))
        self.show()

    def text(self, t, size=11, bold=False, colour="black", **pack):
        x = self.tk.Label(self.right, text=t, bg="white", fg=colour, font=(self.face, size, "bold" if bold else "normal"), justify="left", anchor="w", wraplength=455)
        x.pack(fill="x", **pack)
        return x

    def options(self):
        return {**{k: v.get() for k, v in self.v.items()}, "port": int(self.port.get())}

    def show(self):
        for c in self.right.winfo_children():
            c.destroy()
        self.back["state"] = "normal" if self.page == 1 else "disabled"
        self.next["state"], self.no["state"] = "normal", "normal"
        self.next["text"] = ("NEXT", "INSTALL", "NEXT", "FINISH")[self.page]
        (self.welcome, self.choose, self.install, self.done)[self.page]()

    def welcome(self):
        self.tk.Label(self.right, image=self.logo, bg="white").pack(anchor="w")
        self.text("CYBER PATROL", 26, True, RED, pady=(14, 0))
        self.text("SETUP WIZARD", 13, True, pady=(0, 24))
        self.text("BEFORE YOU START", 11, True)
        self.text("\u2022  CONNECT TO THE INTERNET\n\u2022  KEEP 2 GB FREE\n\u2022  KEEP THIS WINDOW OPEN", pady=(6, 18))
        self.text(str(ROOT), 9)

    def choose(self):
        self.text("OPTIONS", 20, True, RED, pady=(0, 16))
        for k, t in (("ocr", "READ TEXT IN SCREENSHOTS"), ("speech", "SPOKEN COMPLAINTS, TAMIL AND ENGLISH"), ("practice", "PRACTICE WEBSITES AND ACCOUNTS"), ("icon", "DESKTOP ICON"))[:3 if "--panel" in sys.argv else 4]:  # Setup.exe makes its own icons

            self.ttk.Checkbutton(self.right, text=t, variable=self.v[k]).pack(anchor="w")
        f = self.tk.Frame(self.right, bg="white")
        f.pack(anchor="w", pady=(20, 0))
        self.tk.Label(f, text="PORT", bg="white", font=(self.face, 11, "bold")).pack(side="left", padx=(0, 12))
        self.ttk.Entry(f, textvariable=self.port, width=8, font=(self.face, 11)).pack(side="left")
        self.warn = self.text("", 10, True, RED, pady=(12, 0))

    def install(self):
        self.next["state"], self.busy, self.began = "disabled", True, time.time()
        self.text("INSTALLING", 20, True, RED, pady=(0, 14))
        self.bar = self.ttk.Progressbar(self.right, style="Red.Horizontal.TProgressbar", mode="determinate", maximum=100)
        self.bar.pack(fill="x")
        self.now = self.text("", 10, True, pady=(10, 12))
        self.list = self.text("", 10)
        o = self.o
        self.total, self.at = STEPS + o["ocr"] + o["speech"], 0.0
        setup_env.start(o["ocr"], o["speech"])
        self.watch()

    def watch(self):
        st = list(setup_env.STATE["steps"])
        done = sum(s["state"] != "running" for s in st)
        goal = 100 * done / self.total
        self.at = goal if self.at < goal else min(self.at + .08, goal + 90 / self.total)  # moves on slowly inside a long step
        self.bar["value"] = self.at
        run = next((s for s in st if s["state"] == "running"), None)
        sec = int(time.time() - self.began)
        self.now["text"] = "%s   %d:%02d" % (run["label"].upper() if run else "", sec // 60, sec % 60)
        mark = {"ok": "\u2713", "running": "\u25B8", "error": "\u2717", "skipped": "\u2013"}
        self.list["text"] = "\n".join("%s  %s" % (mark[s["state"]], s["label"].upper()) for s in st)
        if setup_env.STATE["running"]:
            self.w.after(150, self.watch)
            return
        self.busy = False
        if setup_env.STATE["ok"]:
            self.bar["value"] = 100
            keep(self.o)
            self.note = ""
            if self.o["icon"] and "--panel" not in sys.argv:
                try:
                    shortcut()
                except Exception:
                    self.note = "THE DESKTOP ICON COULD NOT BE MADE. USE %s" % ("start.bat" if os.name == "nt" else "start.sh")
            self.page = 3
            self.show()
        else:
            bad = next((s for s in st if s["state"] == "error"), {"label": "SETUP", "detail": ""})
            self.now.configure(text="STOPPED AT: " + bad["label"].upper(), fg=RED)
            self.list["text"] = bad["detail"][:700]
            self.back["state"] = "normal"

    def done(self):
        self.no["state"] = "disabled"
        self.tk.Label(self.right, image=self.logo, bg="white").pack(anchor="w")
        self.text("READY", 26, True, RED, pady=(14, 14))
        self.text("HTTP://127.0.0.1:%d" % self.o["port"], 12, True, pady=(0, 14))
        left = [s for s in setup_env.STATE["steps"] if s["state"] == "skipped"]
        if left or self.note:
            self.text("\n".join(["NOT INSTALLED: " + s["label"].upper() for s in left] + [self.note] * bool(self.note)), 10, True, RED, pady=(0, 14))
        if "--panel" not in sys.argv:  # the control panel is waiting behind this window
            self.ttk.Checkbutton(self.right, text="START NOW", variable=self.v["open"]).pack(anchor="w")

    def go(self, d):
        if self.page == 1 and d > 0:
            t = self.port.get().strip()
            if not t.isdigit() or not 1024 <= int(t) <= 65535:
                self.warn["text"] = "PORT: 1024 TO 65535"
                return
            self.o = self.options()
        if self.page == 3:
            if "--panel" not in sys.argv and self.v["open"].get():
                launch()
            self.w.destroy()
            return
        self.page = 1 if self.page == 2 else self.page + d
        self.show()

    def cancel(self):
        from tkinter import messagebox
        if self.page < 3 and not messagebox.askyesno("CYBER PATROL", "STOP THE INSTALLATION?" if self.busy else "CLOSE SETUP?"):
            return
        self.w.destroy()
        if self.busy:
            os._exit(1)


if __name__ == "__main__":
    if "--text" not in sys.argv:
        try:
            import tkinter
            Wizard(tkinter).w.mainloop()
            sys.exit(0)
        except (ImportError, RuntimeError) as e:
            print("NO WINDOW (%s)" % e)
        except Exception as e:
            if type(e).__name__ != "TclError":
                raise
            print("NO WINDOW (%s)" % e)
    sys.exit(as_text("--yes" in sys.argv))
