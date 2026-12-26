"""Linked databases: earlier records of the office, read-only, used for correlation.

Only the columns a person chose are read into a local index: identifiers to compare, and a few columns to show with a match.
Nothing is ever written to the linked database.
"""
import json
import re
import threading

from . import intel, pipeline, rules, secrets_file, store
from .pipeline import Trouble

SCHEMA = """
CREATE TABLE IF NOT EXISTS db_links(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE, cfg TEXT, tbl TEXT, cols TEXT, enabled INTEGER DEFAULT 1, state TEXT DEFAULT '',
  error TEXT, fix TEXT, rows INTEGER, records INTEGER DEFAULT 0, idents INTEGER DEFAULT 0, truncated INTEGER DEFAULT 0, synced TEXT, who TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS db_records(id INTEGER PRIMARY KEY AUTOINCREMENT, link_id INTEGER, row INTEGER, shown TEXT, node TEXT);
CREATE TABLE IF NOT EXISTS db_index(link_id INTEGER, type TEXT, value TEXT, record INTEGER);
CREATE INDEX IF NOT EXISTS ix_dbi ON db_index(type,value);
CREATE INDEX IF NOT EXISTS ix_dbr ON db_index(record);
CREATE INDEX IF NOT EXISTS ix_dbl ON db_index(link_id);
CREATE INDEX IF NOT EXISTS ix_dbrl ON db_records(link_id);
"""
KINDS = {"sqlite": "SQLite file", "mysql": "MySQL or MariaDB", "postgresql": "PostgreSQL (also Supabase, Neon, RDS)", "mongodb": "MongoDB (also Atlas)", "mssql": "SQL Server (also Azure SQL)", "oracle": "Oracle"}
COLUMNS = [("ignore", "Do not read"), ("show", "Show with a match"), ("ref", "Record number"), ("mixed", "Text: find identifiers in it"), ("domain", "Domain"), ("url", "Website address"), ("ip", "IP address"), ("nameserver", "Nameserver"),
           ("certificate", "Certificate SHA-256"), ("registrant", "Registrant"), ("phone", "Phone"), ("email", "Email"), ("upi", "UPI ID"), ("bank_account", "Bank account"), ("crypto_wallet", "Crypto wallet"), ("social", "Social media account"), ("gstin", "GSTIN")]
KNOWN = {k for k, _ in COLUMNS}
FIELDS = ("kind", "place", "host", "port", "database", "user", "path", "tls", "ca")
LIMIT = 200_000
_busy = threading.Lock()
SHOW = re.compile(r"(?i)reported on|status|categor|type|amount|date|time|district|state|action|remark|bank|crime|section|station")
REF = re.compile(r"(?i)^(?:_?id|.*(?:complaint|case|ack|fir|ref|record|petition).*(?:id|no|num|number)?)$")


def start():
    with store.db() as c:
        c.executescript(SCHEMA)
    store.run("UPDATE db_links SET state='' WHERE state='reading'")


def conf(b):
    """Only known connection fields, trimmed. The password is handled apart."""
    c = {k: str(b.get(k) or "").strip() for k in FIELDS}
    if c["kind"] not in KINDS:
        raise Trouble("No database type was chosen.", "Choose the type of your database from the list.")
    if c["tls"] not in ("off", "on", "verify"):
        c["tls"] = "off"
    return c


def _ask(cfg, password, **more):
    return pipeline.worker_json("dbpull", stdin=json.dumps({**cfg, "password": password, **more}), timeout=180)


def _login(b):
    """Details from the form, or of a saved link when only its id is given."""
    if b.get("id"):
        l = one(b["id"])
        cfg = json.loads(l["cfg"])
        if cfg["kind"] != "sqlite" and cfg["user"] and not secrets_file.has("db:%d" % l["id"]):
            raise Trouble("The password of %s was not saved and the app was restarted." % l["name"], "Press Change, enter the password again and save.")
        return cfg, secrets_file.get("db:%d" % l["id"])
    cfg, pw = conf(b), str(b.get("password") or "")
    if not pw and b.get("old"):  # the form of a saved link: its password is used only for the same server
        was = json.loads(one(b["old"])["cfg"])
        if (was["host"], was["user"]) == (cfg["host"], cfg["user"]):
            pw = secrets_file.get("db:%d" % int(b["old"]))
    return cfg, pw


def one(i):
    l = store.one("SELECT * FROM db_links WHERE id=?", int(i))
    if not l:
        raise KeyError("Not found")
    return l


def test(b):
    """Connect and count. A failure is an answer too: what went wrong and one line that solves it."""
    try:
        cfg, pw = _login(b)
        r = _ask(cfg, pw, test=True)
    except Trouble as e:
        return {"ok": False, "error": e.error, "fix": e.fix}
    known = [t["rows"] for t in r["tables"] if t["rows"] is not None]
    warn = ""
    if not r["tables"]:
        warn = "The connection works, but there is no table that this user can see. Check the database name and the permissions of the user."
    elif cfg["place"] == "cloud" and cfg["tls"] == "off" and cfg["kind"] != "sqlite":
        warn = "The connection is not encrypted. For a cloud database choose an encrypted connection."
    elif cfg["user"].lower() in ("root", "postgres", "sa", "admin", "system", "sys") or cfg["user"].lower().startswith("postgres."):
        warn = "It works, but this is an administrator account. A separate user with read permission only is safer."
    return {"ok": True, "tables": r["tables"], "more": r["more"], "version": r["version"], "ms": r["ms"], "encrypted": r["encrypted"], "total": sum(known), "warning": warn}


def guess(header, values):
    """What a column holds, from its name and up to 200 of its values."""
    vals = [str(v).strip() for v in values if str(v or "").strip()]
    head = header.replace("_", " ")
    if re.search(r"(?i)\b(?:name ?servers?|ns ?\d?)\b", head) and any("." in v for v in vals):
        return "nameserver"
    if re.search(r"(?i)registrant|registered (?:by|to)", head):
        return "registrant"
    if re.search(r"(?i)cert|thumbprint|fingerprint|sha ?256", head) and vals and all(re.fullmatch(r"[0-9a-fA-F: ]{64,95}", v) for v in vals):
        return "certificate"
    n, every = {}, 0
    for v in vals:
        types = {e["type"] for e in rules.cell_entities(v[:2000], header)[0]} & KNOWN
        if len(v) > 80 and not re.match(r"https?://", v):
            types = {"mixed"} if types else types
        every += bool(types)
        for t in types:
            n[t] = n.get(t, 0) + 1
    if vals and n:
        t, k = max(n.items(), key=lambda x: (x[1], x[0] == "url"))
        if t != "mixed" and k >= .6 * len(vals):
            return "url" if t == "domain" and n.get("url", 0) >= .6 * len(vals) else t
        if every >= .05 * len(vals):
            return "mixed"
    if REF.match(header.strip()):
        return "ref"
    return "show" if SHOW.search(head) and not re.search(r"(?i)victim|complainant|address|mother|father", head) else "ignore"


def columns(b):
    """The columns of one table with a suggestion for each, and three example rows."""
    cfg, pw = _login(b)
    if not b.get("table"):
        raise Trouble("No table was chosen.", "Press Test connection and choose a table from the list.")
    t = _ask(cfg, pw, table=b["table"], limit=200)["data"]
    if not t["rows"]:
        raise Trouble("The table %s is empty." % b["table"], "Choose a table that has rows; the test shows the count of each.")
    return {"columns": [{"name": c, "use": guess(c, [r[i] for r in t["rows"]]), "examples": list(dict.fromkeys(str(r[i])[:60] for r in t["rows"] if str(r[i] or "").strip()))[:3]} for i, c in enumerate(t["columns"])], "uses": COLUMNS}


def save(b, who):
    cfg, name, table = conf(b), str(b.get("name") or "").strip()[:80], str(b.get("table") or "")
    cols = {str(k): v for k, v in (b.get("cols") or {}).items() if v in KNOWN and v != "ignore"}
    if not name:
        raise Trouble("The link has no name.", "Enter a name that colleagues recognise, for example Old complaints 2024.")
    if not table:
        raise Trouble("No table was chosen.", "Press Test connection and choose a table.")
    if not set(cols.values()) - {"show", "ref"}:
        raise Trouble("No column holds an identifier to compare.", "Set at least one column to Domain, IP address, Phone, UPI ID or another identifier.")
    old = one(b["id"]) if b.get("id") else None
    if store.one("SELECT 1 AS x FROM db_links WHERE name=? AND id<>?", name, old["id"] if old else 0):
        raise Trouble("Another link has this name.", "Choose a different name.")
    if old:
        i = old["id"]
        store.update("db_links", i, name=name, cfg=cfg, tbl=table, cols=cols, error=None, fix=None)
    else:
        i = store.run("INSERT INTO db_links(name,cfg,tbl,cols,who,created) VALUES(?,?,?,?,?,?)", name, json.dumps(cfg), table, json.dumps(cols), who, store.now())
    if b.get("password") or not old:
        secrets_file.put("db:%d" % i, str(b.get("password") or ""), bool(b.get("remember")))
    store.system_log("database_linked", {"name": name, "type": cfg["kind"], "place": cfg["place"], "host": cfg["host"] or cfg["path"], "table": table, "columns": cols, "by": who})
    read(i)
    return i


def read(i, wait=False):
    """Fill the local index again, in the background."""
    l = one(i)
    if l["state"] == "reading":
        raise Trouble("This link is being read right now.", "Wait until it has finished.")
    _login({"id": i})
    store.update("db_links", l["id"], state="reading", error=None, fix=None)
    t = threading.Thread(target=_read, args=(l,), daemon=True)
    t.start()
    if wait:
        t.join()


def idents(use, v):
    """[(type, value)] to compare for one cell."""
    if use == "mixed":
        out = [(e["type"], e["value"]) for e in rules.cell_entities(v[:20000])[0] if e["type"] in KNOWN]
    elif use == "registrant":
        out = [("registrant", " ".join(v.lower().split()))]
    elif use == "nameserver":
        out = [("nameserver", x.lower().strip(".")) for x in re.split(r"[\s,;|]+", v) if "." in x]
    elif use == "certificate":
        out = [("certificate", re.sub(r"[^0-9a-f]", "", v.lower()))]
    elif use == "ip":
        out = [("ip", x.strip()) for x in re.split(r"[\s,;|]+", v) if x.strip()]
    else:
        out = [(use, v)]
    more = []
    for t, x in out:
        if t in ("domain", "url"):
            h = intel.norm("domain", re.sub(r"^\w+://", "", rules.refang(x)))
            if rules.looks_like_domain(h):
                more += [("domain", h), ("domain", rules.registrable(h))]
            elif re.fullmatch(r"\d+(?:\.\d+){3}", h):
                more.append(("ip", h))
        elif t in intel.TYPES and t not in ("nameserver", "certificate", "ip"):
            more.append((t, intel.norm(t, x)))
        else:
            more.append((t, x))
    return list(dict.fromkeys((t, x[:300]) for t, x in more if x))


def _read(l):
    i = l["id"]
    with _busy:  # one at a time: a large table takes memory
        try:
            cfg, pw = _login({"id": i})
            use = json.loads(l["cols"])
            t = pipeline.read_database({**cfg, "password": pw, "table": l["tbl"], "limit": LIMIT}, 180)["data"]
            gone = [c for c in use if c not in t["columns"]]
            if gone:
                raise Trouble("The table no longer has the column %s." % ", ".join(gone), "Press Change and choose the columns again.")
            pos = [(k, c, u) for k, c in enumerate(t["columns"]) if (u := use.get(c))]
            recs, idx, n, base = [], [], 0, None
            with store.db() as c:
                base = c.execute("SELECT COALESCE(MAX(id),0) FROM db_records").fetchone()[0]
            for r, row in enumerate(t["rows"], 1):
                found = [(i, a, b, base + r) for k, _, u in pos if u not in ("show", "ref") and row[k] not in (None, "") for a, b in idents(u, str(row[k]))]
                if found:
                    recs.append((base + r, i, r, json.dumps({name: str(row[k])[:200] for k, name, u in pos if u in ("show", "ref") and row[k] not in (None, "")}, ensure_ascii=False)))
                    idx += found
            with store.db() as c:
                if not c.execute("SELECT 1 FROM db_links WHERE id=?", (i,)).fetchone():
                    return
                c.execute("DELETE FROM db_index WHERE link_id=?", (i,))
                c.execute("DELETE FROM db_records WHERE link_id=?", (i,))
                c.executemany("INSERT INTO db_records(id,link_id,row,shown) VALUES(?,?,?,?)", recs)
                c.executemany("INSERT INTO db_index VALUES(?,?,?,?)", idx)
            store.update("db_links", i, state="ok", rows=len(t["rows"]), records=len(recs), idents=len(idx), truncated=int(t["truncated"]), synced=store.now(), error=None, fix=None)
        except Exception as e:
            store.update("db_links", i, state="error", error=getattr(e, "error", None) or "%s: %s" % (type(e).__name__, str(e)[:200]), fix=getattr(e, "fix", "") or "Press Read again. If it stays, press Test connection.")


def daily(old):
    """Called by the background loop: read links again whose copy is older than a day and whose password is at hand."""
    for l in store.rows("SELECT * FROM db_links WHERE enabled=1 AND state='ok' AND synced<?", old):
        try:
            read(l["id"], wait=True)
        except (Trouble, KeyError):
            pass


def remove(i):
    l = one(i)
    with store.db() as c:
        for t, k in (("db_index", "link_id"), ("db_records", "link_id"), ("db_links", "id")):
            c.execute("DELETE FROM %s WHERE %s=?" % (t, k), (l["id"],))
    secrets_file.put("db:%d" % l["id"], "")
    store.system_log("database_unlinked", {"name": l["name"]})


def public():
    out = []
    for l in store.rows("SELECT * FROM db_links ORDER BY id"):
        cfg = json.loads(l["cfg"])
        out.append({**l, "cfg": cfg, "cols": json.loads(l["cols"]), "type": KINDS[cfg["kind"]], "password_kept": secrets_file.has("db:%d" % l["id"])})
    return out


def find(typ, value, limit=20):
    """Earlier records with this identifier: (total, [{link, table, row, shown, domains}])."""
    q = "FROM db_index x JOIN db_links l ON l.id=x.link_id AND l.enabled=1 WHERE x.type=? AND x.value=?"
    n = store.one("SELECT COUNT(DISTINCT x.record) AS n " + q, typ, value)["n"]
    if not n:
        return 0, []
    rs = store.rows("SELECT DISTINCT r.id,r.row,r.shown,l.name,l.tbl " + q.replace("WHERE", "JOIN db_records r ON r.id=x.record WHERE") + " LIMIT ?", typ, value, limit)
    for r in rs:
        r["shown"] = json.loads(r["shown"])
        r["domains"] = sorted({rules.registrable(d["value"]) for d in store.rows("SELECT value FROM db_index WHERE record=? AND type='domain'", r["id"])})
    return n, rs
