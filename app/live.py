"""What is happening right now, for a person who watches the run of one case or complaint.

Kept in memory only: the evidence itself is in the case folder, with its own hashes. A picture is handed out only while its SHA-256 is
still the one the browser process reported when it took the picture.
"""
import hashlib
import itertools
import re
import threading
from collections import OrderedDict

from . import store

KEEP, MOST = 300, 400
_lock, _logs, _no = threading.Lock(), OrderedDict(), itertools.count(1)  # "job:7" or "run:3" -> {"events": [], "places": [], "jobs": {}}


def _log(key):
    x = _logs.get(key)
    if x is None:
        x = _logs[key] = {"events": [], "places": [], "jobs": {}}
        while len(_logs) > KEEP:
            _logs.popitem(last=False)
    return x


def say(key, stage, text, state="ok", **more):
    """more: pic and sha256 (a picture in one of the places of this job), url."""
    with _lock:
        e = _log(key)["events"]
        if len(e) < MOST:
            e.append({"n": next(_no), "time": store.now(), "stage": stage, "text": str(text)[:500], "state": state, **more})


def place(key, folder):
    """A folder in which pictures of this job lie. The files move once, from the staging folder to the case."""
    with _lock:
        _log(key)["places"].append(folder)


def clear(key):
    with _lock:
        _logs.pop(key, None)


def follow(key, job, name):
    """The events of this job belong to the run as well."""
    with _lock:
        _log(key)["jobs"][job] = name


def events(key):
    with _lock:
        x = _logs.get(key)
        if not x:
            return []
        out = [dict(e) for e in x["events"]]
        for job, name in x["jobs"].items():
            out += [{**e, "of": name} for e in (_logs.get(job) or {"events": []})["events"]]
    return sorted(out, key=lambda e: e["n"])


def picture(key, sha, saved=None):
    """Return a live picture only when its content still matches the announced hash.

    The run log can outlive a worker's in-memory list of folders, so completed
    captures may need a checked lookup under their case's capture directory.
    """
    with _lock:
        x = _logs.get(key)
        logs = [x, *(_logs[j] for j in x["jobs"] if j in _logs)] if x else []
        found = [(e["pic"], list(l["places"])) for l in logs for e in l["events"] if e.get("sha256") == sha and e.get("pic")]
    for name, places in found:
        for d in reversed(places):
            try:
                b = (d / name).read_bytes()
            except OSError:
                continue
            if hashlib.sha256(b).hexdigest() == sha:
                return b
    if saved is not None:
        names = {name for name, _ in found if isinstance(name, str) and re.fullmatch(r"(?:pages/)?[\w.-]{1,80}", name)}
        for name in names:
            for p in saved.rglob(name.rsplit("/", 1)[-1]):
                if p.relative_to(saved).as_posix() not in (name,) and not p.relative_to(saved).as_posix().endswith("/" + name):
                    continue
                try:
                    b = p.read_bytes()
                except OSError:
                    continue
                if hashlib.sha256(b).hexdigest() == sha:
                    return b
    raise KeyError("Not found")
