"""Case folders (DATE_TIME_ID), SQLite index and the hash-chained audit log."""
import hashlib
import json
import re
import secrets
import os
import sqlite3
import threading
from collections import deque
from contextlib import contextmanager
from datetime import datetime, timezone

from . import config

LOCK = threading.RLock()
ACTOR = threading.local()  # .name is the signed-in user while a request is handled
SCHEMA = """
CREATE TABLE IF NOT EXISTS cases(id TEXT PRIMARY KEY, folder TEXT, title TEXT, analyst TEXT, purpose TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS sources(id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, name TEXT, kind TEXT, folder TEXT,
  path TEXT, sha256 TEXT, size INTEGER, status TEXT, template TEXT, mode TEXT, steps TEXT DEFAULT '[]',
  checks TEXT DEFAULT '[]', validation TEXT DEFAULT '{}', stats TEXT DEFAULT '{}', sealed INTEGER DEFAULT 0, created TEXT);
CREATE TABLE IF NOT EXISTS entities(id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, source_id INTEGER, tbl TEXT, row INTEGER,
  col TEXT, type TEXT, value TEXT, raw TEXT, origin TEXT, confidence REAL, note TEXT);
CREATE INDEX IF NOT EXISTS ix_ent ON entities(case_id, type, value);
CREATE INDEX IF NOT EXISTS ix_ent_src ON entities(source_id);
CREATE TABLE IF NOT EXISTS remarks(id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, source_id INTEGER, tbl TEXT, row INTEGER,
  col TEXT, text TEXT, status TEXT, remark TEXT);
CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, url TEXT, purpose TEXT, scope TEXT,
  requested_by TEXT, approved_by TEXT, status TEXT, outcome TEXT, detail TEXT, folder TEXT, attempts TEXT DEFAULT '[]',
  source_id INTEGER, created TEXT, finished TEXT);
CREATE TABLE IF NOT EXISTS complaints(id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, source_id INTEGER, tbl TEXT, row INTEGER, ref TEXT, refkey TEXT DEFAULT '',
  date TEXT, category TEXT, narrative TEXT, fields TEXT DEFAULT '{}');
CREATE INDEX IF NOT EXISTS ix_cmp ON complaints(case_id);
CREATE TABLE IF NOT EXISTS sites(id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, url TEXT, host TEXT, domain TEXT, job_id INTEGER,
  profile TEXT DEFAULT '{}', fingerprint TEXT, analysed TEXT, created TEXT, UNIQUE(case_id, url));
CREATE TABLE IF NOT EXISTS site_complaints(site_id INTEGER, complaint_id INTEGER, UNIQUE(site_id, complaint_id));
CREATE TABLE IF NOT EXISTS domain_info(id INTEGER PRIMARY KEY AUTOINCREMENT, domain TEXT, time TEXT, data TEXT);
CREATE INDEX IF NOT EXISTS ix_dom ON domain_info(domain);
CREATE TABLE IF NOT EXISTS watches(id INTEGER PRIMARY KEY AUTOINCREMENT, site_id INTEGER, case_id TEXT, url TEXT UNIQUE, name TEXT, items TEXT, hours INTEGER, state TEXT, gen INTEGER DEFAULT 0,
  who TEXT, changed_by TEXT, added TEXT, next_check TEXT, last_check TEXT, problem TEXT, baseline TEXT, first TEXT, state_now TEXT);
CREATE TABLE IF NOT EXISTS flagged(site_id INTEGER PRIMARY KEY, state TEXT, added TEXT, who TEXT, time TEXT, reason TEXT, reference TEXT, fingerprint TEXT);
CREATE TABLE IF NOT EXISTS log_numbers(id INTEGER PRIMARY KEY AUTOINCREMENT, site_id INTEGER, reference TEXT, time TEXT);
CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, site_id INTEGER, time TEXT, kind TEXT, level TEXT,
  old TEXT, new TEXT, seen TEXT, detail TEXT DEFAULT '{}');
CREATE TABLE IF NOT EXISTS reviews(id INTEGER PRIMARY KEY AUTOINCREMENT, site_id INTEGER, time TEXT, who TEXT, decision TEXT, website_type TEXT,
  fraud_type TEXT, remarks TEXT, evidence TEXT, flags TEXT DEFAULT '{}', fingerprint TEXT);
CREATE TABLE IF NOT EXISTS lessons(id INTEGER PRIMARY KEY AUTOINCREMENT, review_id INTEGER, site_id INTEGER, time TEXT, who TEXT, url TEXT, said TEXT, right TEXT,
  harmful INTEGER, decision TEXT, signs TEXT, flags TEXT, groups TEXT, state TEXT);
CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY AUTOINCREMENT, batch TEXT, case_id TEXT, complaint_id INTEGER, options TEXT, steps TEXT DEFAULT '[]',
  status TEXT, who TEXT, folder TEXT, outputs TEXT DEFAULT '[]', created TEXT, finished TEXT);
CREATE TABLE IF NOT EXISTS intel_sources(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE, url TEXT, meaning TEXT, reliability REAL, enabled INTEGER,
  updated TEXT, entries INTEGER DEFAULT 0, error TEXT);
CREATE TABLE IF NOT EXISTS intel(id INTEGER PRIMARY KEY AUTOINCREMENT, source_id INTEGER, type TEXT, value TEXT, domain TEXT, status TEXT, category TEXT,
  reason TEXT, date TEXT, action TEXT, action_date TEXT, ref TEXT, added TEXT, UNIQUE(source_id, type, value, status));
CREATE INDEX IF NOT EXISTS ix_int ON intel(type, value);
CREATE INDEX IF NOT EXISTS ix_int_dom ON intel(domain);
CREATE INDEX IF NOT EXISTS ix_int_domain_len ON intel(length(domain), domain, status, source_id);
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE COLLATE NOCASE, role TEXT, salt TEXT, hash TEXT, active INTEGER DEFAULT 1, created TEXT);
CREATE TABLE IF NOT EXISTS tickets(id INTEGER PRIMARY KEY AUTOINCREMENT, ticket TEXT UNIQUE, case_id TEXT, complaint_id INTEGER, run_id INTEGER, state TEXT, error TEXT,
  language TEXT, spoken INTEGER DEFAULT 0, created TEXT);
CREATE INDEX IF NOT EXISTS ix_ticket_complaint ON tickets(complaint_id, id);
CREATE TABLE IF NOT EXISTS requests(id INTEGER PRIMARY KEY AUTOINCREMENT, ticket TEXT, kind TEXT, text TEXT, created TEXT, answer TEXT DEFAULT '', done TEXT, done_by TEXT);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


_idle, KEEP = deque(), 12  # open connections that wait for the next question


def on_network(folder):
    """The write-ahead log keeps an index in shared memory. On a network disk that can lose the latest entries, so the plain journal is used there."""
    try:
        path = str(folder.resolve())
        if os.name == "nt":
            import ctypes
            return path.startswith("\\\\") or ctypes.windll.kernel32.GetDriveTypeW(path[:3]) == 4  # 4: network drive
        best = ("", "")
        for line in open("/proc/mounts", encoding="utf-8", errors="replace"):
            at, kind = line.split()[1:3]
            at = at.replace("\\040", " ")
            if (path + "/").startswith(at.rstrip("/") + "/") and len(at) >= len(best[0]):
                best = (at, kind)
        return best[1].startswith(("fuse.", "nfs", "cifs", "smb", "9p", "ceph", "glusterfs"))
    except (OSError, ValueError, AttributeError):
        return False


def _take():
    try:
        return _idle.pop()
    except IndexError:
        con = sqlite3.connect(config.DATA / "app.db", timeout=30, check_same_thread=False, cached_statements=256)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA temp_store=MEMORY")
        return con


def _give(con):
    if len(_idle) < KEEP:
        _idle.append(con)
    else:
        con.close()


@contextmanager
def db():
    """One change at a time. An error takes back everything that was changed inside."""
    with LOCK:
        con = _take()
        try:
            yield con
            con.commit()
        except sqlite3.OperationalError:  # perhaps the disk failed: this connection is not used again
            con.close()
            raise
        except BaseException:
            con.rollback()
            _give(con)
            raise
        _give(con)


def close():
    while _idle:
        _idle.pop().close()


def init():
    config.prepare()
    with db() as c:
        c.execute("PRAGMA journal_mode=%s" % ("TRUNCATE" if on_network(config.DATA) else "WAL"))
        c.executescript(SCHEMA)
        if "role" not in {r[1] for r in c.execute("PRAGMA table_info(entities)")}:
            c.execute("ALTER TABLE entities ADD COLUMN role TEXT DEFAULT ''")
        if "email" not in {r[1] for r in c.execute("PRAGMA table_info(users)")}:
            c.execute("ALTER TABLE users ADD COLUMN email TEXT DEFAULT ''")
        if "consent" not in {r[1] for r in c.execute("PRAGMA table_info(tickets)")}:
            c.execute("ALTER TABLE tickets ADD COLUMN consent TEXT DEFAULT ''")
        if "read_by" not in {r[1] for r in c.execute("PRAGMA table_info(complaints)")}:
            c.execute("ALTER TABLE complaints ADD COLUMN read_by TEXT DEFAULT ''")
        if "window" not in {r[1] for r in c.execute("PRAGMA table_info(jobs)")}:
            c.execute("ALTER TABLE jobs ADD COLUMN window INTEGER DEFAULT 0")
        for table, col in (("jobs", "restarts INTEGER DEFAULT 0"), ("jobs", "copies TEXT DEFAULT '[]'"), ("runs", "restarts INTEGER DEFAULT 0"), ("jobs", "pages INTEGER DEFAULT 0"), ("jobs", "engine TEXT DEFAULT ''"), ("users", "title TEXT DEFAULT ''"), ("sources", "again TEXT DEFAULT ''")):
            if col.split()[0] not in {r[1] for r in c.execute("PRAGMA table_info(%s)" % table)}:
                c.execute("ALTER TABLE %s ADD COLUMN %s" % (table, col))


def rows(sql, *args):
    """Questions run side by side: with the write-ahead log a reader never waits for a writer, or for another reader."""
    if sql.lstrip()[:6].upper() != "SELECT":
        with db() as c:
            return [dict(r) for r in c.execute(sql, args)]
    con = _take()
    try:
        cur = con.execute(sql, args)
        names = [d[0] for d in cur.description]
        found = [dict(zip(names, r)) for r in cur.fetchall()]
    except sqlite3.OperationalError:
        con.close()
        raise
    except BaseException:
        _give(con)
        raise
    _give(con)
    return found


def change(sql, *args):
    """The number of rows that were changed."""
    with db() as c:
        return c.execute(sql, args).rowcount


def one(sql, *args):
    r = rows(sql, *args)
    return r[0] if r else None


def run(sql, *args):
    with db() as c:
        return c.execute(sql, args).lastrowid


def update(table, id_, **kw):
    kw = {k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v for k, v in kw.items()}
    run("UPDATE %s SET %s WHERE id=?" % (table, ",".join(k + "=?" for k in kw)), *kw.values(), id_)


def get_setting(key, default=None):
    r = one("SELECT value FROM settings WHERE key=?", key)
    return json.loads(r["value"]) if r else default


def set_setting(key, value):
    run("INSERT OR REPLACE INTO settings VALUES(?,?)", key, json.dumps(value))


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def safe_name(name):
    """Keep only the last path part and characters that are legal on Windows and Linux."""
    name = re.split(r"[\\/]", name)[-1]
    name = re.sub(r'[\x00-\x1f<>:"|?*\u202a-\u202e\u2066-\u2069]', "_", name).strip(" .")
    if re.match(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", name):
        name = "_" + name
    return name[-120:] or "unnamed"


def date_time_id():
    return datetime.now().strftime("%Y-%m-%d_%H-%M-%S_") + secrets.token_hex(3).upper()


def case_dir(case_id):
    c = one("SELECT folder FROM cases WHERE id=?", case_id)
    if not c:
        raise KeyError("Case not found")
    return config.CASES / c["folder"]


def create_case(title, analyst, purpose):
    if not (title.strip() and analyst.strip() and purpose.strip()):
        raise ValueError("Case title, analyst and purpose are all required.")
    folder = date_time_id()
    for d in config.CASE_FOLDERS:
        (config.CASES / folder / d).mkdir(parents=True)
    run("INSERT INTO cases VALUES(?,?,?,?,?,?)", folder, folder, title.strip(), analyst.strip(), purpose.strip(), now())
    audit(folder, analyst, "case_created", {"title": title, "purpose": purpose, "folders": config.CASE_FOLDERS})
    return folder


def extra_folders(case_id):
    d = case_dir(case_id)
    return sorted(p.name for p in d.iterdir() if p.is_dir() and p.name not in config.CASE_FOLDERS)


def add_folder(case_id, name):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}", name or ""):
        raise ValueError("Folder names may use letters, digits, - and _ (40 characters at most).")
    p = case_dir(case_id) / name
    if any(q.name.lower() == name.lower() for q in p.parent.iterdir()):
        raise ValueError("That folder already exists.")
    p.mkdir()
    audit(case_id, None, "folder_added", {"folder": name})


def free_path(folder, name):
    p, n = folder / name, 1
    while p.exists():
        stem, dot, ext = name.rpartition(".")
        p = folder / ("%s_%d%s%s" % (stem or ext, n, dot if stem else "", ext if stem else ""))
        n += 1
    return p


def actor():
    return getattr(ACTOR, "name", None)


def system_log(action, detail=None):
    """Changes that belong to no single case: users, rules, intelligence sources."""
    with LOCK, open(config.DATA / "logs" / "system.jsonl", "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"time": now(), "who": actor() or "system", "action": action, "detail": detail or {}}, ensure_ascii=False) + "\n")


def _entry_hash(e):
    return hashlib.sha256(json.dumps({k: v for k, v in e.items() if k != "hash"}, sort_keys=True,
                                     ensure_ascii=False).encode()).hexdigest()


def _last_line(path):
    """Read from the end: a log of 100,000 entries costs the same as a log of ten."""
    try:
        with open(path, "rb") as f:
            left, tail = f.seek(0, 2), b""
            while left and b"\n" not in tail.rstrip(b"\n"):
                step = min(left, 1 << 13)
                left -= step
                f.seek(left)
                tail = f.read(step) + tail
    except FileNotFoundError:
        return b""
    return tail.rstrip(b"\n").rsplit(b"\n", 1)[-1]


def audit(case_id, who, action, detail=None):
    with LOCK:
        path = case_dir(case_id) / "logs" / "audit.jsonl"
        prev, n = "0" * 64, 0
        line = _last_line(path)
        if line:
            last = json.loads(line)
            prev, n = last["hash"], last["n"]
        who = who or actor()
        if not who:
            who = one("SELECT analyst FROM cases WHERE id=?", case_id)["analyst"]
        e = {"n": n + 1, "time": now(), "who": who, "action": action, "detail": detail or {}, "prev": prev}
        e["hash"] = _entry_hash(e)
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")


def read_audit(case_id):
    """Return (entries, first broken entry number or None)."""
    path = case_dir(case_id) / "logs" / "audit.jsonl"
    out, prev, broken = [], "0" * 64, None
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        try:
            e = json.loads(line)
            ok = e["prev"] == prev and e["hash"] == _entry_hash(e) and e["n"] == i
            prev = e["hash"]
        except (ValueError, KeyError):
            e, ok = {"n": i, "action": "unreadable entry", "detail": {}, "time": "", "who": ""}, False
        if not ok and broken is None:
            broken = i
        out.append(e)
    return out, broken
