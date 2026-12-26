"""Passwords of linked databases and keys of reference websites.

They live in one file next to the signing keys, readable only by the account that runs the app. They are never sent back to the
browser, never written to a case, a log or an output, and are left out of ZIP files.
"""
import json
import os

from . import config, store

_mem = {}


def _path():
    return config.KEYS / "connections.json"


def _read():
    try:
        return json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def put(name, value, keep=True):
    """keep=False: only until the app is closed."""
    with store.LOCK:
        _mem.pop(name, None)
        d = _read()
        d.pop(name, None)
        if value and keep:
            d[name] = value
        elif value:
            _mem[name] = value
        tmp = _path().with_suffix(".tmp")
        tmp.unlink(missing_ok=True)
        with os.fdopen(os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.replace(tmp, _path())


def get(name):
    return _mem.get(name) or _read().get(name) or ""


def has(name):
    return bool(get(name))
