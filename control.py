#!/usr/bin/env python3
"""CYBER PATROL control panel: one window with START, STOP and the link of the app. Standard library only.

usage: python control.py [--start | --stop]     --start presses START right away, --stop stops the app without a window (used by Setup)
On first use it opens the setup wizard (install.py). The app itself runs in the background, without a console window.
"""
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
DATA, LOG = ROOT / "data", ROOT / "data" / "logs" / "app.log"
CHOICE, PID, OWN = DATA / "install.json", DATA / "app.pid", DATA / "panel.pid"
RED, GREEN, SAND, INK = "#790B13", "#16724A", "#FAF5EE", "#000000"
WIN = os.name == "nt"
HIDDEN = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if WIN else {}


def python():
    """The console Python beside pythonw, so that everything started later shares one hidden console."""
    p = Path(sys.executable)
    q = p.with_name("python.exe")
    return str(q if WIN and p.name.lower() == "pythonw.exe" and q.exists() else p)


def choice():
    try:
        return json.loads(CHOICE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def hello(port):
    """None: nothing there. False: another program. Otherwise the answer of the app."""
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open("http://127.0.0.1:%d/api/hello" % port, timeout=2) as r:
            d = json.load(r)
            return d if d.get("app") == "cyber-patrol" else False
    except (OSError, ValueError, AttributeError):
        with socket.socket() as s:
            s.settimeout(.4)
            return False if s.connect_ex(("127.0.0.1", port)) == 0 else None


def begin(o):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    kw = HIDDEN if WIN else {"start_new_session": True}
    with open(LOG, "w", encoding="utf-8") as f:
        p = subprocess.Popen([python(), str(ROOT / "run.py"), "--port", str(o.get("port", 8000)), "--no-browser"] + (["--demo"] if o.get("practice") else []),
                             cwd=ROOT, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}, **kw)
    PID.write_text(str(p.pid))
    return p


def ours(pid):
    """Is this process number still our app? Numbers are used again after a restart of the computer."""
    try:
        if WIN:
            out = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid, "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=20, **HIDDEN).stdout
            return "python" in out.lower()
        os.kill(pid, 0)
        cmd = Path("/proc/%d/cmdline" % pid)
        return any(n in cmd.read_bytes() for n in (b"run.py", b"control.py")) if cmd.exists() else True
    except (OSError, subprocess.SubprocessError):
        return False


def end(PID=PID):
    """Stop the app with its browsers. False when it was not started from this window."""
    try:
        pid = int(PID.read_text())
    except (OSError, ValueError):
        return False
    if not ours(pid):
        return False
    if WIN:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=30, **HIDDEN)
    else:
        os.kill(pid, signal.SIGTERM) if PID == OWN else os.killpg(pid, signal.SIGTERM)
    PID.unlink(missing_ok=True)
    return True


class Panel:
    def __init__(self, go):
        w = self.w = tk.Tk()
        w.title("CYBER PATROL")
        w.configure(bg="white")
        w.resizable(False, False)
        names = set(w.tk.call("font", "families"))
        self.face = next((f for f in ("Segoe UI", "Helvetica Neue", "Noto Sans", "DejaVu Sans", "Liberation Sans") if f in names), "TkDefaultFont")
        logo = tk.PhotoImage(file=ROOT / "web" / "tn-emblem.png")
        self.logo = tk.PhotoImage(file=ROOT / "app" / "defaults" / "emblem.png")
        w.iconphoto(True, logo)
        self.state, self.port, self.proc, self.since, self.note = None, 8000, None, 0, ""
        head = tk.Frame(w, bg=SAND, padx=22, pady=14)
        head.pack(fill="x")
        tk.Label(head, image=self.logo, bg=SAND).pack(side="left")
        tk.Label(head, text="CYBER PATROL", bg=SAND, fg=RED, font=(self.face, 20, "bold")).pack(side="left", padx=14)
        tk.Frame(w, bg=RED, height=3).pack(fill="x")
        body = tk.Frame(w, bg="white", padx=26, pady=22)
        body.pack(fill="both")
        row = tk.Frame(body, bg="white")
        row.pack(fill="x")
        self.dot = tk.Canvas(row, width=18, height=18, bg="white", highlightthickness=0)
        self.dot.pack(side="left")
        self.lamp = self.dot.create_oval(2, 2, 16, 16, outline="", fill="#8A7F78")
        self.word = tk.Label(row, text="STOPPED", bg="white", fg=INK, font=(self.face, 14, "bold"))
        self.word.pack(side="left", padx=10)
        self.main = self.button(row, "START", self.toggle, True)
        self.main.pack(side="right")
        self.link = tk.Label(body, text="", bg="white", fg=RED, font=(self.face, 17, "bold underline"), cursor="hand2", anchor="w", takefocus=1)
        self.link.pack(fill="x", pady=(24, 2))
        for e in ("<Button-1>", "<Return>", "<space>"):
            self.link.bind(e, lambda _: self.open())
        self.info = tk.Label(body, text="", bg="white", fg=INK, font=(self.face, 11), justify="left", anchor="nw", wraplength=430, height=3)
        self.info.pack(fill="x", pady=(4, 12))
        tools = tk.Frame(body, bg="white")
        tools.pack(fill="x")
        for t, f in (("SETTINGS", self.settings), ("FOLDER", lambda: self.show(DATA)), ("LOG", lambda: self.show(LOG)), ("SETUP", self.setup)):
            self.button(tools, t, f).pack(side="left", padx=(0, 8))
        tk.Frame(body, bg="white", width=450, height=1).pack()
        w.protocol("WM_DELETE_WINDOW", self.close)
        self.draw()
        threading.Thread(target=self.watch, daemon=True).start()
        if go:
            w.after(300, lambda: self.state is not True and self.toggle())

    def button(self, at, text, do, strong=False):
        b = tk.Button(at, text=text, command=do, font=(self.face, 13 if strong else 10, "bold"), bg=RED if strong else "white", fg="white" if strong else INK, activebackground="#5A070D" if strong else SAND,
                      activeforeground="white" if strong else INK, disabledforeground="#EBDCDC", relief="flat" if strong else "solid", bd=0 if strong else 1, padx=30 if strong else 12, pady=9 if strong else 6, cursor="hand2", highlightthickness=1, highlightbackground="white", highlightcolor=INK)
        b.bind("<Return>", lambda e: b.invoke())
        return b

    # state: None stopped, "wait" starting or stopping, True running
    def draw(self):
        on, wait = self.state is True, self.state == "wait"
        self.dot.itemconfig(self.lamp, fill=GREEN if on else "#E3A53A" if wait else "#8A7F78")
        self.word["text"] = "RUNNING" if on else self.doing if wait else "STOPPED"
        self.main.config(text="STOP" if on else "START", state="disabled" if wait else "normal")
        self.link["text"] = "http://127.0.0.1:%d" % self.port if on else ""
        self.info["text"] = self.note

    def look(self):
        """One look at the port. Runs beside the window, so the window never hangs."""
        o = choice() or {}
        port = int(o.get("port", 8000))
        d = hello(port)
        if self.state == "wait":
            if self.doing == "STARTING":
                if d:
                    self.set(True, port, d)
                    self.w.after(0, self.open)
                elif self.proc and self.proc.poll() is not None:
                    self.set(None, port, None, self.last())
                elif time.time() - self.since > 120:
                    self.set(None, port, None, "THE APP DID NOT ANSWER IN 2 MINUTES. OPEN LOG")
            elif d is None:
                self.set(None, port, None)
        elif d:
            self.set(True, port, d)
        elif d is False:
            self.set(None, port, None, "PORT %d IS USED BY ANOTHER PROGRAM. CHOOSE ANOTHER NUMBER IN SETTINGS" % port)
        else:
            self.set(None, port, None, self.note if self.state is None else "")

    def last(self):
        try:
            l = [x.strip() for x in LOG.read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
        except OSError:
            l = []
        return "THE APP STOPPED. " + (l[-1][:200] if l else "OPEN LOG")

    def set(self, state, port, d, note=""):
        if d:
            note = "PRESS THE LINK TO OPEN THE APP" + ("\nFIRST SIGN-IN: CREATE YOUR ADMIN ACCOUNT" if d.get("first_run") else "")
        self.state, self.port, self.note = state, port, note
        self.w.after(0, self.draw)

    def watch(self):
        while True:
            try:
                self.look()
            except (RuntimeError, tk.TclError):
                return
            except Exception as e:
                self.note = str(e)[:200]
            time.sleep(.7 if self.state == "wait" else 2)

    def toggle(self):
        if self.state == "wait":
            return
        if self.state is True:
            self.doing, self.state, self.note = "STOPPING", "wait", ""
            self.draw()
            if not end():
                self.state, self.note = True, "THE APP WAS STARTED ELSEWHERE. CLOSE IT THERE"
            return self.draw()
        o = choice()
        if not o:
            return self.setup()
        if hello(int(o.get("port", 8000))) is False:
            self.note = "PORT %d IS USED BY ANOTHER PROGRAM. CHOOSE ANOTHER NUMBER IN SETTINGS" % int(o.get("port", 8000))
            return self.draw()
        self.doing, self.state, self.note, self.since = "STARTING", "wait", "THE FIRST START CAN TAKE A MINUTE", time.time()
        self.draw()
        self.proc = begin(o)

    def open(self):
        if self.state is True:
            webbrowser.open("http://127.0.0.1:%d" % self.port)

    def show(self, p):
        p = p if p.exists() else DATA
        if WIN:
            os.startfile(p)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def settings(self):
        o = choice() or {"port": 8000, "practice": False}
        t = tk.Toplevel(self.w, bg="white", padx=24, pady=20)
        t.title("SETTINGS")
        t.resizable(False, False)
        t.transient(self.w)
        port, practice = tk.StringVar(value=str(o.get("port", 8000))), tk.BooleanVar(value=bool(o.get("practice")))
        row = tk.Frame(t, bg="white")
        row.pack(anchor="w")
        tk.Label(row, text="PORT", bg="white", font=(self.face, 11, "bold")).pack(side="left", padx=(0, 12))
        e = tk.Entry(row, textvariable=port, width=8, font=(self.face, 12), relief="solid", bd=1)
        e.pack(side="left")
        tk.Checkbutton(t, text="PRACTICE WEBSITES AND ACCOUNTS", variable=practice, bg="white", activebackground="white", font=(self.face, 11)).pack(anchor="w", pady=14)
        warn = tk.Label(t, text="", bg="white", fg=RED, font=(self.face, 10, "bold"))
        warn.pack(anchor="w")

        def save():
            if not port.get().isdigit() or not 1024 <= int(port.get()) <= 65535:
                warn["text"] = "PORT: 1024 TO 65535"
                return
            if self.state is True:
                warn["text"] = "PRESS STOP FIRST"
                return
            DATA.mkdir(exist_ok=True)
            CHOICE.write_text(json.dumps({**o, "port": int(port.get()), "practice": practice.get()}, indent=1), encoding="utf-8")
            self.note = ""
            t.destroy()
            self.draw()
        self.button(t, "SAVE", save, True).pack(anchor="e", pady=(10, 0))
        t.bind("<Return>", lambda _: save())
        t.bind("<Escape>", lambda _: t.destroy())
        e.focus_set()

    def setup(self):
        if self.state is True:
            self.note = "PRESS STOP FIRST, THEN SETUP"
            return self.draw()
        self.w.destroy()
        wizard()
        main(False)

    def close(self):
        if self.state is True:
            from tkinter import messagebox
            a = messagebox.askyesnocancel("CYBER PATROL", "STOP THE APP TOO?\n\nNO: IT KEEPS RUNNING AND THE LINK STILL WORKS")
            if a is None:
                return
            if a:
                end()
        self.w.destroy()


def wizard():
    return subprocess.call([python(), str(ROOT / "install.py"), "--panel"], cwd=ROOT, **HIDDEN)


def main(go):
    p = Panel(go)
    DATA.mkdir(exist_ok=True)
    OWN.write_text(str(os.getpid()))
    p.w.mainloop()
    OWN.unlink(missing_ok=True)


if __name__ == "__main__":
    if "--stop" in sys.argv:
        end(OWN)  # an open window would keep files of its Python in use
        end()
        time.sleep(1)
        sys.exit(0)
    if not choice():
        wizard()
        if not choice():
            sys.exit(0)  # setup was closed
        main(True)
    else:
        main("--start" in sys.argv)
