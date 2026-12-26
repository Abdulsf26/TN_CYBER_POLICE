"""The linking engine: one network over all cases, kept up to date by itself.

Every new complaint, file, captured page, analysed website and record of a linked database becomes a node. Phone numbers, UPI IDs, accounts, websites, wallets and
so on become nodes too, each only once, so two complaints that name the same number meet at that number. A group is everything that hangs
together through strong connections (union-find, updated in place). Weak connections (same IP address, same nameserver, same name of a
person, same story) are drawn, but never join groups by themselves.

It follows the tables of the app by their row numbers, so every way in is covered: imports, the public page, captures, and rows that came in
while the engine was not running. A link is a lead for an officer, never a proof.
"""
import hashlib
import heapq
import json
import re
import threading
import time
import zlib
from collections import defaultdict
from urllib.parse import urlsplit

from . import correlate, intel, rules, store, tuning

SCHEMA = """
CREATE TABLE IF NOT EXISTS gnodes(id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT UNIQUE, kind TEXT, value TEXT, label TEXT, grp INTEGER, aside TEXT DEFAULT '', case_id TEXT, ref INTEGER, first TEXT);
CREATE INDEX IF NOT EXISTS ix_gv ON gnodes(value);
CREATE INDEX IF NOT EXISTS ix_gn ON gnodes(grp, kind);
CREATE TABLE IF NOT EXISTS gedges(a INTEGER, b INTEGER, kind TEXT, weight REAL, joins INTEGER, source_id INTEGER, detail TEXT, time TEXT, UNIQUE(a, b, kind, source_id));
CREATE INDEX IF NOT EXISTS ix_ga ON gedges(a);
CREATE INDEX IF NOT EXISTS ix_gba ON gedges(b, a);
CREATE INDEX IF NOT EXISTS ix_gs ON gedges(source_id);
CREATE TABLE IF NOT EXISTS gstory(band INTEGER, node INTEGER, PRIMARY KEY(band, node)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS gmatch(node INTEGER PRIMARY KEY, time TEXT, count INTEGER, via TEXT, seen TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS gsites(site_id INTEGER PRIMARY KEY, analysed TEXT);
"""
PAY = {"upi", "bank_account", "crypto_wallet", "gstin", "utr", "card"}
CONTACT = {"phone", "email", "social", "imei", "aadhaar", "pan", "passport", "voter_id", "vehicle", "mac", "file_hash", "cin"}
WEAK = {"person_name": .2, "organisation": .2, "upi_handle": 0, "ifsc": 0}
JOIN = .5     # a connection at least this strong puts both ends into one group
STEP = 1500   # rows per transaction, so that the app stays quick during a large import
SHOW = 260    # nodes in one picture
OPEN = {"complaint", "record", "file"}
_wake, _busy = threading.Event(), threading.Lock()
STATE = {"busy": False, "left": 0, "error": ""}


def init():
    from . import linkdb  # it needs the import module, which needs this one
    with store.db() as c:
        c.executescript(SCHEMA + linkdb.SCHEMA)
        if "node" not in {r[1] for r in c.execute("PRAGMA table_info(db_records)")}:
            c.execute("ALTER TABLE db_records ADD COLUMN node TEXT")
        c.execute("CREATE INDEX IF NOT EXISTS ix_dbn ON db_records(node)")


def start():
    init()
    old = not store.get_setting("graph") and store.one("SELECT COUNT(*) AS n FROM complaints")["n"]
    threading.Thread(target=_loop, args=(old,), daemon=True).start()


def poke():
    _wake.set()


def _loop(old=0):
    while True:
        try:
            sync()
            STATE["error"] = ""
            if old:  # the first build over existing data is no news
                store.run("UPDATE gmatch SET seen=? WHERE seen=''", store.now())
                old = 0
        except Exception as e:
            STATE.update(error=str(e)[:200], busy=False)
            print("graph:", repr(e), flush=True)
        _wake.wait(3)
        _wake.clear()


# ---- what becomes which node ----

def _weights():
    w = tuning.get()["links"]
    return {k: v / 100 for k, v in w.items()}


def weight(typ, w):
    if typ in WEAK:
        return WEAK[typ]
    if typ in PAY:
        return w["pay"]
    if typ in CONTACT:
        return w["contact"]
    return {"domain": .8, "url": .85, "apk": .7, "ip": w["ip"], "ns": w["ns"], "cert": w["cert"], "track": w["track"], "icon": w["icon"]}.get(typ, .3)


def place(typ, value):
    """(kind, value, reason to set it aside). Addresses on one website meet at the website; on large platforms each address stays alone."""
    v = str(value).strip()
    if typ in ("url", "domain"):
        host = (urlsplit(v if "://" in v else "http://" + v).hostname or "").lower().rstrip(".") if typ == "url" else v.lower().rstrip(".")
        host = host[4:] if host.startswith("www.") else host
        if not host:
            return None
        reg = rules.registrable(host)
        platform = reg in rules.SOCIAL or reg in correlate.COMMON or intel.shared_platform(host)
        good = intel.trusted(host)
        if typ == "url" and (platform or good):
            u = urlsplit(v if "://" in v else "http://" + v)
            path = u.path.rstrip("/") + ("?" + u.query if u.query else "")
            if len(path) > 1:
                return "url", host + path, ""
        if platform and host != reg and not good:
            return "domain", host, ""
        return "domain", reg, "official or very common website" if platform or good else ""
    if typ == "phone":
        d = re.sub(r"\D", "", v)
        if len(d) < 7 or re.match(r"(?:91)?1[89]00\d{6,7}$", d):
            return typ, v, "helpline or short number"
    if v.lower() in correlate.COMMON or typ == "ip" and re.match(r"(?:10|127|0|192\.168|169\.254)\.", v):
        return typ, v, "very common value"
    return typ, v, ""


def real_number(ref):
    """An acknowledgement number that means the same complaint everywhere, not just 'row 5'."""
    r = str(ref or "").strip()
    return r.lower() if len(r) >= 8 and any(x.isdigit() for x in r) and not r.startswith("row ") else ""


def complaint_key(c):
    r = real_number(c["ref"])
    return "complaint:" + r if r else "complaint:%s/%s/%s" % (c["source_id"], c["tbl"], c["row"])


class Batch:
    """Collects nodes and edges, then writes them in one transaction and joins the groups."""

    def __init__(self):
        self.nodes, self.edges, self.placed = {}, [], {}

    def node(self, key, kind, value, label, aside="", case=None, ref=None):
        self.nodes.setdefault(key, (kind, value, label, aside, case, ref))
        return key

    def ident(self, typ, value):
        p = self.placed.get((typ, value), 0)
        if p == 0:
            p = self.placed[(typ, value)] = place(typ, value)
        return self.node("%s:%s" % (p[0], p[1].lower()), p[0], p[1], p[1], p[2]) if p and p[1] else None

    def edge(self, a, b, kind, w, source=0, detail=""):
        if a and b and a != b and w > 0:
            self.edges.append((a, b, kind, round(w, 3), source or 0, detail))

    def save(self):
        """Returns the ids of the nodes whose connections changed."""
        if not self.nodes:
            return set()
        now, keys, have = store.now(), list(self.nodes), {}
        with store.db() as c:
            c.execute("PRAGMA cache_size=-32000")
            c.executemany("INSERT INTO gnodes(key,kind,value,label,aside,case_id,ref,first) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET ref=excluded.ref, case_id=excluded.case_id WHERE excluded.ref IS NOT NULL", [(k, *v, now) for k, v in self.nodes.items()])
            c.execute("UPDATE gnodes SET grp=id WHERE grp IS NULL")
            for i in range(0, len(keys), 800):
                for r in c.execute("SELECT id,key,grp,aside FROM gnodes WHERE key IN (%s)" % ",".join("?" * len(keys[i:i + 800])), keys[i:i + 800]):
                    have[r["key"]] = r
            fresh, up = [], {}
            for a, b, kind, w, src, detail in self.edges:
                x, y = have[a], have[b]
                joins = int(w >= JOIN)
                n = c.execute("INSERT OR IGNORE INTO gedges VALUES(?,?,?,?,?,?,?,?)", (x["id"], y["id"], kind, w, joins, src, detail, now)).rowcount
                if n:
                    fresh.append(x["id"])
                    fresh.append(y["id"])
                    if joins and not x["aside"] and not y["aside"]:
                        _union(up, x["grp"], y["grp"])
            _write(c, up)
        return set(fresh)


def _root(up, g):
    while up.get(g, g) != g:
        up[g] = up.get(up[g], up[g])
        g = up[g]
    return g


def _union(up, a, b):
    a, b = _root(up, a), _root(up, b)
    if a != b:
        up[max(a, b)] = min(a, b)


def _write(c, up):
    c.executemany("UPDATE gnodes SET grp=? WHERE grp=?", [(_root(up, g), g) for g in list(up) if _root(up, g) != g])


# ---- same story: complaints written from the same script ----

def _marks(text):
    w = re.findall(r"(?:[^\W\d_]|[\u0900-\u0963\u0980-\u0dff]){2,}", re.sub(r"\S*[@/]\S*|\S+\.\w{2,}\S*", " ", (text or "").lower()))[:400]
    if len(w) < 12:
        return []
    s = {zlib.crc32(" ".join(w[i:i + 3]).encode()) for i in range(len(w) - 2)}
    return [min((x * m + 0x9E3779B9 * m) & 0xFFFFFFFF ^ (x >> 7) for x in s) for m in range(3, 67, 2)]  # 32 numbers that stay alike when the texts are alike


NEAR = 40  # a text sent out a thousand times is compared with its first forty: the group is the same and the time grows with the number of complaints, not with its square


def _story(todo):
    """todo: (key, node id, marks) in the order of arrival."""
    if not todo:
        return set()
    b, at, pairs = Batch(), defaultdict(list), []
    todo = [(key, node, [zlib.crc32(b"%d:%x:%x" % (i, m[i], m[i + 1])) << 4 | i // 2 for i in range(0, 32, 2)]) for key, node, m in todo]
    every = sorted({x for t in todo for x in t[2]})
    with store.db() as c:
        c.execute("PRAGMA cache_size=-32000")
        c.execute("BEGIN")
        for i in range(0, len(every), 800):
            for r in c.execute("SELECT band, node FROM gstory WHERE band IN (%s)" % ",".join("?" * len(every[i:i + 800])), every[i:i + 800]):
                if len(at[r["band"]]) < NEAR:
                    at[r["band"]].append(r["node"])
        for key, node, bands in todo:
            n = defaultdict(int)
            for x in bands:
                for o in at[x]:
                    n[o] += o != node
                if len(at[x]) < NEAR and node not in at[x]:
                    at[x].append(node)
            for o, k in sorted(n.items(), key=lambda x: (-x[1], x[0]))[:4]:
                sim = (k / 16) ** .5  # share of equal bands -> likeness of the texts
                if sim >= .6:
                    pairs.append((key, o, sim))
        names = {o: c.execute("SELECT key FROM gnodes WHERE id=?", (o,)).fetchone()["key"] for o in {p[1] for p in pairs}}
        c.executemany("INSERT OR IGNORE INTO gstory VALUES(?,?)", sorted((x, node) for _, node, bands in todo for x in bands))
    for key, o, sim in pairs:
        for k in (key, names[o]):
            b.nodes.setdefault(k, ("", "", "", "", None, None))
        b.edge(key, names[o], "Same story", min(.45, .5 * sim), 0, "Wording is about %d%% alike" % round(100 * sim))
    return b.save()


# ---- following the data ----

def _mark():
    return store.get_setting("graph", {"ent": 0, "comp": 0})


def sync():
    """Take in everything that is new. Returns the number of nodes that got a new connection."""
    with _busy:
        m, touched, w = _mark(), set(), _weights()
        top = store.one("SELECT (SELECT IFNULL(MAX(id),0) FROM entities) AS e, (SELECT IFNULL(MAX(id),0) FROM complaints) AS c")
        if top["e"] < m["ent"] or top["c"] < m["comp"]:
            m = {"ent": 0, "comp": 0}
        try:
            while True:
                rows = store.rows("SELECT * FROM complaints WHERE id>? ORDER BY id LIMIT ?", m["comp"], STEP)
                if not rows:
                    break
                STATE.update(busy=True, left=top["c"] - m["comp"] + top["e"] - m["ent"])
                touched |= _complaints(rows)
                m["comp"] = rows[-1]["id"]
                store.set_setting("graph", m)
            while True:
                rows = store.rows("SELECT * FROM entities WHERE id>? ORDER BY id LIMIT ?", m["ent"], STEP)
                if not rows:
                    break
                STATE.update(busy=True, left=top["e"] - m["ent"])
                touched |= _entities(rows, w)
                m["ent"] = rows[-1]["id"]
                store.set_setting("graph", m)
            sites = store.rows("SELECT s.id FROM sites s LEFT JOIN gsites g ON g.site_id=s.id WHERE s.analysed IS NOT NULL AND (g.site_id IS NULL OR g.analysed<>s.analysed) ORDER BY s.id")
            for s in sites:
                STATE.update(busy=True, left=len(sites))
                new = _site(store.one("SELECT * FROM sites WHERE id=?", s["id"]), w)
                for i in new:  # a website that now meets another one may connect the complaints behind it
                    touched |= {r["a"] for r in store.rows("SELECT e.a FROM gedges e JOIN gnodes n ON n.id=e.a WHERE e.b=? AND n.kind='complaint' LIMIT 500", i)}
                touched |= new
            touched |= _databases(w)
            if touched:
                _match(touched)
        finally:
            STATE.update(busy=False, left=0)
        return len(touched)


def _complaints(rows):
    b = Batch()
    for c in rows:
        b.node(complaint_key(c), "complaint", c["ref"], c["ref"] if not c["ref"].startswith("row ") else c["ref"] + ", source %d" % c["source_id"], "", c["case_id"], c["id"])
    nums = sorted({n for c in rows if (n := real_number(c["ref"]))})
    for i in range(0, len(nums), 800):  # the same complaint in a linked database
        for r in store.rows("SELECT key, value, label FROM gnodes WHERE kind='record' AND key LIKE 'db:%%' AND value IN (%s)" % ",".join("?" * len(nums[i:i + 800])), *nums[i:i + 800]):
            b.nodes.setdefault(r["key"], ("record", r["value"], r["label"], "", None, None))
            b.edge("complaint:" + r["value"], r["key"], "Same complaint number", .95, -int(r["key"].split(":")[1]), r["label"])
    out = b.save()
    ids = {}
    keys = sorted({complaint_key(c) for c in rows})
    for i in range(0, len(keys), 800):
        ids.update((r["key"], r["id"]) for r in store.rows("SELECT id, key FROM gnodes WHERE key IN (%s)" % ",".join("?" * len(keys[i:i + 800])), *keys[i:i + 800]))
    todo = [(complaint_key(c), ids[complaint_key(c)], m) for c in rows for m in (_marks(c["narrative"]),) if m]
    return out | _story(todo)


def _entities(rows, w):
    ids = sorted({r["source_id"] for r in rows})
    src = {s["id"]: s for i in range(0, len(ids), 800) for s in store.rows("SELECT s.id, s.name, s.kind, s.case_id, (SELECT url FROM jobs j WHERE j.source_id=s.id) AS url FROM sources s WHERE s.id IN (%s)" % ",".join("?" * len(ids[i:i + 800])), *ids[i:i + 800])}
    comp = {}
    for s in ids:
        lo, hi = min(r["row"] or 0 for r in rows if r["source_id"] == s), max(r["row"] or 0 for r in rows if r["source_id"] == s)
        for c in store.rows("SELECT id, source_id, tbl, row, ref FROM complaints WHERE source_id=? AND row BETWEEN ? AND ?", s, lo, hi):
            comp[(s, c["tbl"], c["row"])] = c
    b = Batch()
    for e in rows:
        s = src.get(e["source_id"])
        if not s or e["role"] == "complainant" or e["type"] not in correlate.STRONG | correlate.MEDIUM | {"person_name", "organisation"}:
            continue  # the complainant's own details are not a trace of the suspect
        base = weight(e["type"], w) * (e["confidence"] or .5)
        if s["kind"] == "capture":
            if e["type"] in ("domain", "url", "ip", "person_name", "organisation"):
                continue  # links to other websites are looked at by the website analysis
            b.edge(b.ident("url", s["url"] or ""), b.ident(e["type"], e["value"]), "Shown on the page", base, e["source_id"], (s["url"] or "")[:200])
            continue
        c = comp.get((e["source_id"], e["tbl"], e["row"]))
        if c:
            a = b.node(complaint_key(c), "complaint", c["ref"], c["ref"], "", e["case_id"], c["id"])
        elif re.search(r"(?i)\.(xlsx|xlsm|xls|ods|csv|tsv|json)$", s["name"]) or s["kind"] in ("db", "database"):
            a = b.node("record:%d/%s/%s" % (s["id"], e["tbl"], e["row"]), "record", s["name"], "%s, row %s" % (s["name"], e["row"]), "", e["case_id"], s["id"])
        else:
            a = b.node("file:%d" % s["id"], "file", s["name"], s["name"], "", e["case_id"], s["id"])
        b.edge(a, b.ident(e["type"], e["value"]), "Names", base, e["source_id"], "%s, row %s, %s" % (s["name"], e["row"], e["col"]))
    return b.save()


def _site(s, w):
    p, b = json.loads(s["profile"] or "{}"), Batch()
    a, k = b.ident("url", s["url"]), p.get("keys") or {}
    d = p.get("domain_info") or {}
    say = "%s, analysed %s" % (s["url"], (s["analysed"] or "")[:10])
    for x in k.get("ip") or []:
        b.edge(a, b.ident("ip", x), "Hosted at", w["ip"], 0, say)
    for x in sorted(k.get("ns") or [])[:4]:
        b.edge(a, b.node("ns:" + x.lower(), "ns", x, x), "Nameserver", w["ns"], 0, say)
    for x in k.get("cert") or []:
        b.edge(a, b.node("cert:" + x, "cert", x, "Certificate " + x[:12]), "SSL certificate", w["cert"] if not p.get("cdn") else .1, 0, say)
    for x in k.get("track") or []:
        b.edge(a, b.node("track:" + x.lower(), "track", x, x), "Analytics or chat account", w["track"], 0, say)
    for part, name in (("pay", "Takes payment at"), ("contact", "Shown on the page")):
        for x in k.get(part) or []:
            t, _, v = x.partition(":")
            b.edge(a, b.ident(t, v), name, weight(t, w) * .9, 0, say)
    mail = (d.get("registration") or {}).get("contact_email")
    if mail and "privacy" not in mail.lower() and "proxy" not in mail.lower():
        b.edge(a, b.ident("email", mail), "Registered by", w["reg"], 0, say)
    for o in (p.get("infrastructure") or {}).get("related", []):
        for l in o.get("links", []):
            if re.search(r"(?i)redirect|text|look", l["relation"]):
                b.edge(a, b.ident("domain", o["domain"]), l["relation"], min(.8, (o.get("confidence") or 30) / 100), 0, str(l["detail"])[:200])
    for c in store.rows("SELECT c.* FROM complaints c JOIN site_complaints x ON x.complaint_id=c.id WHERE x.site_id=?", s["id"]):
        b.edge(b.node(complaint_key(c), "complaint", c["ref"], c["ref"], "", c["case_id"], c["id"]), a, "Names", .8, c["source_id"], s["url"])
    out = b.save()
    store.run("INSERT OR REPLACE INTO gsites VALUES(?,?)", s["id"], s["analysed"])
    return out


def _databases(w):
    """The linked databases: each record is a node. When a copy was read again, only what changed is taken in or taken out."""
    have, new = store.get_setting("graph_db", {}), set()
    on = {str(l["id"]): l for l in store.rows("SELECT * FROM db_links WHERE enabled=1")}
    for i in [i for i in have if i not in on]:
        _drop(int(i), set())
        del have[i]
        store.set_setting("graph_db", have)
    for i, l in on.items():
        mark = "%s %s" % (l["synced"], l["cols"])
        if l["state"] != "ok" or not l["synced"] or have.get(i) == mark:
            continue  # while a copy is being read the last one stays in the picture
        uses, last, keep = json.loads(l["cols"]), 0, set()
        there = {r["key"] for r in store.rows("SELECT key FROM gnodes WHERE key LIKE ?", "db:%s:%%" % i)}
        while True:
            rows = store.rows("SELECT * FROM db_records WHERE link_id=? AND id>? ORDER BY id LIMIT ?", l["id"], last, STEP)
            if not rows:
                break
            STATE.update(busy=True, left=max(1, (l["records"] or 0) - len(keep)))
            found, b, at = defaultdict(list), Batch(), []
            for x in store.rows("SELECT type, value, record FROM db_index WHERE link_id=? AND record BETWEEN ? AND ?", l["id"], rows[0]["id"], rows[-1]["id"]):
                found[x["record"]].append((x["type"], x["value"]))
            nums, known = {}, set()
            for r in rows:
                shown, ids = json.loads(r["shown"]), sorted(found[r["id"]])
                num = next((str(shown[c]) for c, u in uses.items() if u == "ref" and shown.get(c)), "")
                key = "db:%s:%s" % (i, hashlib.sha1(json.dumps([shown, ids], sort_keys=True).encode()).hexdigest()[:16])  # stays the same when the table is sorted another way
                keep.add(key)
                at.append((key, r["id"]))
                if key in there:  # unchanged since the last reading
                    continue
                b.node(key, "record", real_number(num) or num.lower(), "%s, %s" % (num or "row %s" % r["row"], l["name"]))
                say = "%s, %s, row %s" % (l["name"], l["tbl"], r["row"])
                for t, v in ids:
                    if t == "nameserver":
                        b.edge(key, b.node("ns:" + v, "ns", v, v), "Nameserver", w["ns"], -l["id"], say)
                    elif t == "certificate":
                        b.edge(key, b.node("cert:" + v, "cert", v, "Certificate " + v[:12]), "SSL certificate", w["cert"], -l["id"], say)
                    elif t == "registrant":
                        b.edge(key, b.ident("organisation", v), "Registered by", WEAK["organisation"], -l["id"], say)
                    else:
                        b.edge(key, b.ident(t, v), "Names", weight(t, w) * .9, -l["id"], say)
                if real_number(num):
                    nums["complaint:" + real_number(num)] = key
            ks = sorted(nums)
            for n in range(0, len(ks), 800):
                known |= {x["key"] for x in store.rows("SELECT key FROM gnodes WHERE key IN (%s)" % ",".join("?" * len(ks[n:n + 800])), *ks[n:n + 800])}
            for k in known:
                b.nodes.setdefault(k, ("complaint", "", "", "", None, None))
                b.edge(k, nums[k], "Same complaint number", .95, -l["id"], l["name"])
            new |= b.save()
            with store.db() as c:
                c.executemany("UPDATE db_records SET node=? WHERE id=?", at)
            last = rows[-1]["id"]
        _drop(l["id"], keep)
        have[i] = mark
        store.set_setting("graph_db", have)
    ids, near = sorted(new), set()
    for i in range(0, len(ids), 800):  # the complaints at the points these records name have news
        part = ids[i:i + 800]
        near |= {r["a"] for r in store.rows("SELECT DISTINCT e.a FROM gedges e JOIN gnodes n ON n.id=e.a WHERE e.b IN (%s) AND n.kind='complaint'" % ",".join("?" * len(part)), *part)}
    return new | near


def _drop(link, keep):
    """Take the records of a linked database out again, except those in keep."""
    gone = [r for r in store.rows("SELECT id, key, grp FROM gnodes WHERE key LIKE ?", "db:%d:%%" % link) if r["key"] not in keep]
    if not gone:
        return
    near = set()
    with store.db() as c:
        for i in range(0, len(gone), 800):
            part = [r["id"] for r in gone[i:i + 800]]
            q = ",".join("?" * len(part))
            near |= {r["a"] for r in c.execute("SELECT DISTINCT e.a FROM gedges e JOIN gnodes n ON n.id=e.a JOIN gedges f ON f.b=e.b WHERE f.a IN (%s) AND n.kind='complaint'" % q, part)}
            c.execute("DELETE FROM gedges WHERE a IN (%s) OR b IN (%s)" % (q, q), part * 2)
            c.execute("DELETE FROM gnodes WHERE id IN (%s)" % q, part)
            c.execute("DELETE FROM gstory WHERE node IN (%s)" % q, part)
    for g in {r["grp"] for r in gone}:
        _regroup(g)
    if near:
        with store.db() as c:
            c.executemany("DELETE FROM gmatch WHERE node=?", [(x,) for x in near])
        _match(near)


def _match(touched):
    """For each complaint with new connections: how many earlier complaints and records share something with it, and what."""
    ids, near, now, out, chains = sorted(touched), {}, store.now(), [], []
    with store.db() as c:
        c.execute("BEGIN")  # one read transaction: opening one per question costs more than the questions
        def meet(i):  # the complaints at one point, oldest first
            if i not in near:
                near[i] = [(r["a"], r["kind"]) for r in c.execute("SELECT DISTINCT e.a, n.kind FROM gedges e INDEXED BY ix_gba CROSS JOIN gnodes n ON n.id=e.a WHERE e.b=? AND n.kind IN ('complaint','record') ORDER BY e.a LIMIT 300", (i,))]
            return near[i]
        for i in range(0, len(ids), 800):
            part = ids[i:i + 800]
            for n in c.execute("SELECT id, grp FROM gnodes WHERE kind='complaint' AND id IN (%s)" % ",".join("?" * len(part)), part).fetchall():
                old, via = set(), set()
                for e in c.execute("SELECT n.id, n.kind, n.label, e.detail FROM (SELECT b AS o, detail FROM gedges WHERE a=? AND weight>=.15 UNION ALL SELECT a, detail FROM gedges INDEXED BY ix_gba WHERE b=? AND weight>=.15) e CROSS JOIN gnodes n ON n.id=e.o WHERE n.aside=''", (n["id"],) * 2).fetchall():
                    x = [(e["id"], e["kind"])] if e["kind"] in ("complaint", "record") else meet(e["id"])
                    x = {o for o, k in x if o < n["id"] or k == "record"}  # the newer complaint is the news, not the older one; a record is always older
                    if x:
                        old |= x
                        via.add(("story", e["detail"]) if e["kind"] == "complaint" else (e["kind"], e["label"]))
                if old:
                    out.append((n["id"], len(old), sorted(via)[:8]))
                else:
                    far = c.execute("SELECT MAX(id) AS id FROM gnodes INDEXED BY ix_gn WHERE grp=? AND kind='complaint' AND id<?", (n["grp"], n["id"])).fetchone()
                    if far["id"]:
                        chains.append((n["id"], far["id"]))
    for a, b in chains:  # no shared point, but a chain over other points; looked up one by one only for a few
        p = path(a, b, strong=True) or [] if len(chains) <= 60 else []
        ns = {x["id"]: x for x in _get(p)}
        out.append((a, 0, [(ns[x]["kind"], ns[x]["label"]) for x in p[1:]]))
    with store.db() as c:
        c.executemany("INSERT INTO gmatch(node,time,count,via) VALUES(?,?,?,?) ON CONFLICT(node) DO UPDATE SET seen=CASE WHEN count<excluded.count THEN '' ELSE seen END, time=CASE WHEN count<excluded.count THEN excluded.time ELSE time END, count=excluded.count, via=excluded.via",
                      [(i, now, n, json.dumps(v, ensure_ascii=False)) for i, n, v in out])


def forget(source_id):
    """An import starts again: its old connections go. Call it after the rows are deleted."""
    with _busy:
        g = [r["grp"] for r in store.rows("SELECT DISTINCT n.grp FROM gedges e JOIN gnodes n ON n.id=e.a WHERE e.source_id=?", source_id)]
        store.run("DELETE FROM gedges WHERE source_id=?", source_id)
        m = _mark()  # the last row numbers are given out again after a deletion, so read on from the last row that is left
        for k, t in (("ent", "entities"), ("comp", "complaints")):
            m[k] = min(m[k], store.one("SELECT IFNULL(MAX(id),0) AS n FROM " + t)["n"])
        store.set_setting("graph", m)
        for x in g:
            _regroup(x)


def _regroup(grp):
    ns = {r["id"]: r["aside"] for r in store.rows("SELECT id, aside FROM gnodes WHERE grp=?", grp)}
    up = {}
    for e in store.rows("SELECT e.a, e.b FROM gedges e JOIN gnodes n ON n.id=e.a WHERE n.grp=? AND e.joins=1", grp):
        if e["b"] in ns and not ns[e["a"]] and not ns[e["b"]]:
            _union(up, e["a"], e["b"])
    with store.db() as c:
        c.executemany("UPDATE gnodes SET grp=? WHERE id=?", [(_root(up, i), i) for i in ns])


def rebuild():
    with _busy:
        with store.db() as c:
            asides = [r["key"] for r in c.execute("SELECT key FROM gnodes WHERE aside='set aside by an officer'")]
            for t in ("gnodes", "gedges", "gstory", "gsites", "gmatch"):
                c.execute("DELETE FROM " + t)
        store.set_setting("graph", {"ent": 0, "comp": 0})
        store.set_setting("graph_db", {})
    sync()
    for k in asides:
        n = store.one("SELECT id FROM gnodes WHERE key=?", k)
        if n:
            aside(n["id"], True)


def aside(i, on):
    """An officer takes a value out of the linking (a bank's helpline, a shared office phone), or puts it back."""
    with _busy:
        n = store.one("SELECT * FROM gnodes WHERE id=?", i)
        if not n:
            raise KeyError("This point is not in the network.")
        store.run("UPDATE gnodes SET aside=? WHERE id=?", "set aside by an officer" if on else "", i)
        if on:
            _regroup(n["grp"])
        else:
            up = {}
            for o in store.rows("SELECT o.grp FROM gedges e JOIN gnodes o ON o.id=CASE WHEN e.a=? THEN e.b ELSE e.a END WHERE (e.a=? OR e.b=?) AND e.joins=1 AND o.aside=''", i, i, i):
                _union(up, n["grp"], o["grp"])
            with store.db() as c:
                _write(c, up)
        near = {r["x"] for r in store.rows("SELECT a AS x FROM gedges WHERE b=?", i)}
        for x in near:
            store.run("DELETE FROM gmatch WHERE node=?", x)
        _match(near)
    store.system_log("network_point_" + ("set_aside" if on else "put_back"), {"kind": n["kind"], "value": n["value"]})


# ---- questions ----

def _links(i, limit=400):
    return store.rows("SELECT e.*, n.id, n.kind AS nkind, n.label, n.aside FROM gedges e JOIN gnodes n ON n.id=CASE WHEN e.a=? THEN e.b ELSE e.a END WHERE e.a=? OR e.b=? ORDER BY e.weight DESC LIMIT ?", i, i, i, limit)


def direct(i, limit=60):
    """Other complaints one shared point away, with everything they share. Several shared points make the connection surer."""
    out = defaultdict(dict)
    for e in _links(i):
        if e["aside"]:
            continue
        if e["nkind"] in ("complaint", "record"):
            out[e["id"]][e["kind"]] = {"kind": "story" if e["nkind"] == "complaint" else "record", "label": e["detail"] if e["nkind"] == "complaint" else e["kind"], "w": e["weight"]}
        elif e["weight"] >= .15:
            for o in store.rows("SELECT e.a, MAX(e.weight) AS w FROM gedges e JOIN gnodes n ON n.id=e.a WHERE e.b=? AND e.a<>? AND n.kind IN ('complaint','record') GROUP BY e.a ORDER BY e.a LIMIT 300", e["id"], i):
                out[o["a"]][e["id"]] = {"kind": e["nkind"], "label": e["label"], "w": min(e["weight"], o["w"])}
    res = []
    for x, via in out.items():
        miss = 1
        for v in via.values():
            miss *= 1 - v["w"]
        res.append({"id": x, "percent": min(99, round(100 * (1 - miss))), "via": sorted(via.values(), key=lambda v: -v["w"])})
    res.sort(key=lambda r: (-r["percent"], r["id"]))
    names = {n["id"]: n for n in _get([r["id"] for r in res[:limit]])}
    return [{**r, **{k: names[r["id"]][k] for k in ("label", "kind", "case_id", "ref", "first")}} if r["id"] in names else r for r in res]


def _get(ids):
    out = []
    for i in range(0, len(ids), 800):
        out += store.rows("SELECT * FROM gnodes WHERE id IN (%s)" % ",".join("?" * len(ids[i:i + 800])), *ids[i:i + 800])
    return out


def status():
    r = store.one("SELECT (SELECT COUNT(*) FROM gnodes) AS nodes, (SELECT COUNT(*) FROM gedges) AS edges, (SELECT COUNT(*) FROM gnodes WHERE kind='complaint') AS complaints, (SELECT COUNT(*) FROM gmatch WHERE seen='') AS fresh")
    r["groups"] = store.one("SELECT COUNT(*) AS n FROM (SELECT grp FROM gnodes WHERE kind IN ('complaint','record') GROUP BY grp HAVING COUNT(*)>1 AND SUM(kind='complaint')>0)")["n"]
    r["databases"] = store.one("SELECT COUNT(*) AS n FROM gnodes WHERE key LIKE 'db:%'")["n"]
    return {**r, **STATE}


def groups(limit=60):
    out = store.rows("SELECT grp, COUNT(*) AS nodes, SUM(kind='complaint') AS complaints, SUM(kind='record') AS records, SUM(kind='domain') AS websites, COUNT(DISTINCT case_id) AS cases, MAX(CASE WHEN kind='complaint' THEN first END) AS last FROM gnodes GROUP BY grp HAVING complaints>0 AND complaints+records>1 ORDER BY complaints DESC, nodes DESC LIMIT ?", limit)
    for g in out:
        g["top"] = store.rows("SELECT n.id, n.kind, n.label, COUNT(DISTINCT e.a) AS n FROM gnodes n JOIN gedges e ON e.b=n.id WHERE n.grp=? AND n.aside='' AND e.joins=1 GROUP BY n.id ORDER BY n DESC, n.id LIMIT 3", g["grp"])
    return out


def matches(limit=60):
    out = store.rows("SELECT m.*, n.label, n.case_id, n.ref, n.grp FROM gmatch m JOIN gnodes n ON n.id=m.node ORDER BY m.seen<>'', m.time DESC, m.node DESC LIMIT ?", limit)
    for m in out:
        m["via"] = json.loads(m["via"])
    return out


def search(q):
    q = q.strip().lower()
    if len(q) < 2:
        return []
    like = "%" + re.sub(r"([%_\\])", r"\\\1", q) + "%"
    d = re.sub(r"[\s\-()+]", "", q)
    more = "%" + d[-10:] + "%" if d.isdigit() and len(d) >= 6 else like
    return store.rows("SELECT n.*, (SELECT COUNT(DISTINCT CASE WHEN a=n.id THEN b ELSE a END) FROM gedges WHERE a=n.id OR b=n.id) AS degree FROM gnodes n WHERE LOWER(n.label) LIKE ? ESCAPE '\\' OR n.value LIKE ? ESCAPE '\\' ORDER BY degree DESC LIMIT 30", like, more)


def picture(grp=None, node=None, case=None, whole=False):
    """Nodes and connections to draw. Include every direct edge around the chosen data."""
    if grp:
        ids = [r["id"] for r in store.rows("SELECT id FROM gnodes WHERE grp=? LIMIT 20000", grp)]
    elif node:
        ids = [node] + [e["id"] for e in _links(node, 120)]
        ids += [r["id"] for r in direct(node)[:40] if r["id"] not in ids]  # the other complaints at the same points
    elif case:
        ids = [r["id"] for r in store.rows("SELECT id FROM gnodes WHERE case_id=? LIMIT 20000", case)]
    else:
        total_nodes = store.one("SELECT COUNT(*) AS n FROM gnodes")["n"]
        if total_nodes <= 5000:
            ids = [r["id"] for r in store.rows("SELECT id FROM gnodes ORDER BY id")]
        else:
            g = store.rows("SELECT grp FROM gnodes WHERE kind IN ('complaint','record') GROUP BY grp HAVING COUNT(*)>1 AND SUM(kind='complaint')>0 ORDER BY COUNT(*) DESC LIMIT 25")
            ids = [r["id"] for x in g for r in store.rows("SELECT id FROM gnodes WHERE grp=? LIMIT 4000", x["grp"])]

    def incident(points):
        """Read edges from either end; edge direction is storage detail, not a graph direction."""
        found = {}
        points = list(points)
        for i in range(0, len(points), 800):
            part = points[i:i + 800]
            q = ",".join("?" * len(part))
            rows = store.rows("SELECT a, b, kind, MAX(weight) AS weight, MAX(joins) AS joins, COUNT(*) AS n FROM gedges WHERE a IN (%s) OR b IN (%s) GROUP BY a, b, kind" % (q, q), *part, *part)
            for e in rows:
                found[(e["a"], e["b"], e["kind"])] = e
        return found

    inside, edges, frontier = set(ids), {}, set(ids)
    # A case needs two hops: its identifier, then the other cases or records using that identifier.
    # Other views need one hop to include weak links that cross a strong-link group boundary.
    hops = 2 if case else 1
    for _ in range(hops):
        got = incident(frontier)
        edges.update(got)
        far = {e["b"] if e["a"] in frontier else e["a"] for e in got.values()} - inside
        if not far:
            break
        inside.update(far)
        frontier = far
    edges = list(edges.values())
    deg = defaultdict(set)
    for e in edges:
        if e["a"] in inside and e["b"] in inside:
            deg[e["a"]].add(e["b"])
            deg[e["b"]].add(e["a"])
    total = len(inside)
    keep = sorted(inside, key=lambda i: (i != node, -len(deg[i]), i))
    if total > SHOW:  # grow from the best connected point along the connections, so that what is shown hangs together
        order, keep, had = keep, [], set()
        for start in order:
            heap, n = [(0, start)] if start not in had else [], 0
            while heap and len(keep) < SHOW and n < (SHOW if grp or node else 90):
                i = heapq.heappop(heap)[1]
                if i in had:
                    continue
                had.add(i)
                keep.append(i)
                n += 1
                for o in deg[i]:
                    if o not in had:
                        heapq.heappush(heap, (-len(deg[o]), o))
            while heap:  # the rest of this group is left out
                had.add(heapq.heappop(heap)[1])
            if len(keep) >= SHOW:
                break
    ks = set(keep)
    ns = [{"id": n["id"], "kind": n["kind"], "label": n["label"], "aside": n["aside"], "grp": n["grp"], "case_id": n["case_id"], "ref": n["ref"], "degree": len(deg[n["id"]])} for n in _get(keep)]
    _standing(ns)
    new = {r["node"] for r in store.rows("SELECT node FROM gmatch WHERE seen=''")}
    for n in ns:
        n["fresh"] = n["id"] in new
    return {"nodes": ns, "edges": [e for e in edges if e["a"] in ks and e["b"] in ks], "total": total}


def _standing(ns):
    """Blacklisted and earlier known points are marked in the picture."""
    vals = {(n["kind"], n["label"].lower()): n for n in ns if n["kind"] not in OPEN}
    ks = [k[1] for k in vals]
    for i in range(0, len(ks), 800):
        for r in store.rows("SELECT i.type, i.value, i.status FROM intel i JOIN intel_sources s ON s.id=i.source_id WHERE s.enabled=1 AND i.value IN (%s)" % ",".join("?" * len(ks[i:i + 800])), *ks[i:i + 800]):
            n = vals.get((r["type"], r["value"].lower()))
            if n:
                n["status"] = intel.STATUS.get(r["status"], r["status"])


def details(i):
    n = store.one("SELECT * FROM gnodes WHERE id=?", i)
    if not n:
        raise KeyError("This point is not in the network.")
    _standing([n])
    n["links"] = _links(i, 200)
    n["same_group"] = store.one("SELECT COUNT(*) AS n FROM gnodes WHERE grp=? AND kind IN ('complaint','record')", n["grp"])["n"]
    n["related"] = direct(i, 60)[:60] if n["kind"] in ("complaint", "record") else []
    n["record"] = _shown(n) if n["key"].startswith("db:") else None
    if n["kind"] == "complaint":
        c = store.one("SELECT narrative, date, category FROM complaints WHERE id=?", n["ref"])
        n["complaint"] = c and {**c, "narrative": (c["narrative"] or "")[:600]}
        store.run("UPDATE gmatch SET seen=? WHERE node=?", store.now(), i)
    return n


def _shown(n):
    """What the officer chose to see of a record in a linked database."""
    r = store.one("SELECT shown FROM db_records WHERE node=? LIMIT 1", n["key"])
    return json.loads(r["shown"]) if r else {}


def path(a, b, most=8, strong=False):
    """The shortest way between two points, without the ones that are set aside."""
    if a == b:
        return []
    back, front = {a: None}, [a]
    for _ in range(most):
        nxt = []
        for i in range(0, len(front), 400):
            part = front[i:i + 400]
            q = ",".join("?" * len(part))
            for e in store.rows("SELECT e.a, e.b, e.weight FROM gedges e JOIN gnodes x ON x.id=e.a JOIN gnodes y ON y.id=e.b WHERE (e.a IN (%s) OR e.b IN (%s)) AND x.aside='' AND y.aside='' %s ORDER BY e.weight DESC" % (q, q, "AND e.joins=1" if strong else ""), *part, *part):
                for u, v in ((e["a"], e["b"]), (e["b"], e["a"])):
                    if u in back and v not in back and u in part:
                        back[v] = u
                        nxt.append(v)
        if b in back:
            out = [b]
            while back[out[-1]] is not None:
                out.append(back[out[-1]])
            return out[::-1]
        front = nxt[:20000]
        if not front:
            break
    return None


def way(a, b):
    p = path(a, b)
    if p is None:
        return {"found": False, "nodes": [], "edges": []}
    ns = {n["id"]: n for n in _get(p)}
    ed = [e for x, y in zip(p, p[1:]) for e in store.rows("SELECT a, b, kind, weight, joins, detail FROM gedges WHERE (a=? AND b=?) OR (a=? AND b=?) ORDER BY weight DESC LIMIT 1", x, y, y, x)]
    miss = 1
    for e in ed:
        miss *= e["weight"]
    out = [{"id": n["id"], "kind": n["kind"], "label": n["label"], "aside": n["aside"], "grp": n["grp"], "case_id": n["case_id"], "ref": n["ref"], "degree": 1} for n in (ns[i] for i in p)]
    _standing(out)
    return {"found": True, "nodes": out, "edges": ed, "percent": round(100 * miss), "total": len(p)}


def of_complaint(cid):
    c = store.one("SELECT * FROM complaints WHERE id=?", cid)
    n = c and store.one("SELECT id, grp FROM gnodes WHERE key=?", complaint_key(c))
    if not n:
        return {"node": None, "related": [], "group": 0}
    return {"node": n["id"], "grp": n["grp"], "related": direct(n["id"])[:30], "group": store.one("SELECT COUNT(*) AS n FROM gnodes WHERE grp=? AND kind='complaint'", n["grp"])["n"]}
