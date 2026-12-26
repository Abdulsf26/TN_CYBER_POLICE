"""Sign-in and roles. Passwords are stored as scrypt hashes; sessions live in memory only.

viewer: read. analyst: work on cases and verify classifications. admin: also users, rules, sources, model, routes and Setup.
"""
import hashlib
import hmac
import re
import secrets
import threading
import time

from . import config, store

ROLES = ("viewer", "analyst", "admin")
IDLE, LONGEST = 8 * 3600, 24 * 3600
_slots = threading.BoundedSemaphore(3)
_sessions, _fails, _lock = {}, {}, threading.Lock()
DEMO = {"analyst": "analyst", "viewer": "viewer"}
DEMO_PASSWORD = "practice-only"


def _hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1, dklen=32).hex()


def start():
    """Keep practice accounts confined to practice mode; real installs create their own admin."""
    demo = bool(config.demo_hosts())
    if demo:
        for name, role in DEMO.items():
            if not store.one("SELECT 1 AS x FROM users WHERE name=?", name):
                _put(name, DEMO_PASSWORD, role)
        store.set_setting("demo_accounts", True)
    elif store.get_setting("demo_accounts"):
        # Published practice passwords must never open a real installation.
        for name in DEMO:
            if has(name, DEMO_PASSWORD):
                store.run("DELETE FROM users WHERE name=?", name)
        store.set_setting("demo_accounts", False)


def has(name, password):
    u = store.one("SELECT * FROM users WHERE name=?", name)
    return bool(u and hmac.compare_digest(_hash(password, u["salt"]), u["hash"]))


def _put(name, password, role, email=""):
    salt = secrets.token_hex(16)
    store.run("INSERT INTO users(name,role,salt,hash,created,email) VALUES(?,?,?,?,?,?)", name, role, salt, _hash(password, salt), store.now(), email)
    store.system_log("user_added", {"name": name, "role": role})


def _change(name, password):
    salt = secrets.token_hex(16)
    store.run("UPDATE users SET salt=?, hash=? WHERE name=?", salt, _hash(password, salt), name)


def _good(password):
    if not 9 <= len(password or "") <= 200:
        raise ValueError("The password needs at least 9 characters.")


def change(name, old, new, token):
    """A person changes the own password. Everybody else who is signed in with that name is signed out."""
    if not has(name, (old or "")[:200]):
        time.sleep(1)
        raise ValueError("The present password is wrong.")
    _good(new)
    _change(name, new)
    with _lock:
        for t in [t for t, s in _sessions.items() if s["name"] == name and t != token]:
            del _sessions[t]
    store.system_log("password_changed", {"name": name})


def first_run():
    return store.one("SELECT 1 AS x FROM users WHERE role='admin' AND active=1") is None


def add(name, password, role, email="", title=""):
    name = (name or "").strip()
    if not 2 <= len(name) <= 60:
        raise ValueError("Enter a name of 2 to 60 characters.")
    if role not in ROLES:
        raise ValueError("Choose a role.")
    _good(password)
    if store.one("SELECT 1 AS x FROM users WHERE name=?", name):
        raise ValueError("That name is already in use.")
    email = (email or "").strip().lower()
    if email and not re.fullmatch(r"[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}", email):
        raise ValueError("This is not an email address.")
    if "@" in name:
        raise ValueError("Write the email address in its own field.")
    if email and store.one("SELECT 1 AS x FROM users WHERE email=?", email):
        raise ValueError("That email address is already in use.")
    title = " ".join(str(title or "").split())
    if len(title) > 60:
        raise ValueError("The name of the role is longer than 60 characters.")
    _put(name, password, role, email)
    if title:
        store.run("UPDATE users SET title=? WHERE name=?", title, name)


def set_active(uid, active):
    u = store.one("SELECT * FROM users WHERE id=?", uid)
    if not u:
        raise KeyError("Not found")
    if not active and u["role"] == "admin" and store.one("SELECT COUNT(*) AS n FROM users WHERE role='admin' AND active=1")["n"] < 2:
        raise ValueError("Keep at least one active administrator.")
    store.run("UPDATE users SET active=? WHERE id=?", int(bool(active)), uid)
    with _lock:
        for t in [t for t, s in _sessions.items() if s["name"] == u["name"]]:
            del _sessions[t]
    store.system_log("user_enabled" if active else "user_disabled", {"name": u["name"]})


def login(name, password, addr=""):
    """`name` is the user name or the email address."""
    name, password = str(name or "").strip()[:200], str(password or "")[:1000]
    u = store.one("SELECT * FROM users WHERE active=1 AND (name=? OR email<>'' AND email=?)", name, name.lower())
    key = (u["name"] if u else name).lower()[:60]
    keys = [(key, 5)] + ([("from " + addr, 20)] if addr else [])  # one name, and one computer that tries many names
    with _lock:
        until = max(_fails.get(k, (0, 0))[1] for k, _ in keys)
        if until > time.time():
            raise ValueError("Too many wrong passwords. Try again in %d seconds." % (until - time.time() + 1))
    if not _slots.acquire(timeout=10):  # each check needs 16 MB: only a few at the same time
        raise ValueError("Too many people are signing in. Try again in a moment.")
    try:
        ok = hmac.compare_digest(_hash((password or "")[:200], u["salt"] if u else "00" * 16), u["hash"] if u else "00" * 32)
    finally:
        _slots.release()
    if not ok:
        now = time.time()
        with _lock:
            for k, free in keys:
                n = _fails.get(k, (0, 0))[0] + 1
                _fails[k] = (n, now + min(300, 2 ** min(n - free + 3, 9)) if n >= free else 0)
            if len(_fails) > 5000:  # made-up names must not fill the memory
                for k in sorted(_fails, key=lambda k: _fails[k][1])[:2500]:
                    del _fails[k]
        store.system_log("sign_in_failed", {"name": name[:60]})
        raise ValueError("The email, username or password is wrong.")
    token = secrets.token_urlsafe(32)
    with _lock:
        _fails.pop(key, None)
        _fails.pop("from " + addr, None)
        _sessions[token] = {"name": u["name"], "role": u["role"], "seen": time.time(), "born": time.time()}
    store.system_log("signed_in", {"name": u["name"]})
    return {"token": token, "name": u["name"], "role": u["role"]}


def user(token):
    with _lock:
        s = _sessions.get(token or "")
        if not s:
            return None
        if time.time() - s["seen"] > IDLE or time.time() - s["born"] > LONGEST:
            del _sessions[token]
            return None
        s["seen"] = time.time()
        return dict(s)


def logout(token):
    with _lock:
        _sessions.pop(token or "", None)
