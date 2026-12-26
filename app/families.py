"""Scam families: websites that belong together, the names they will take next, and the fewest letters that reach most of them.

1. Candidates. Shared accounts and servers are found with an index, similar wording and page structure with MinHash and
   locality-sensitive hashing, so 10,000 websites do not need 50 million comparisons.
2. Families. Every candidate is checked exactly. Kruskal's algorithm joins the surest connections first (union-find): the
   connections it uses are the shortest full explanation why a family is one family.
3. Letters. Which provider reaches most of the harm is weighted maximum coverage: greedy with a heap that recounts only
   when needed. It is never worse than 63% of the best possible choice.
"""
import heapq
import json
import math
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

from . import config, intel, names, profile, rules, store

JOIN, BANDS, WIDE, CROWD = .7, 32, 2, 60  # a value used by more websites than CROWD says little
KINDS = {"pay": (.95, "Same payment identifier"), "contact": (.9, "Same contact"), "track": (.9, "Same analytics or chat account"), "cert": (.85, "Same TLS certificate"),
         "icon": (.45, "Same website icon"), "ip": (.4, "Same IP address"), "registration": (.3, "Same registrar and day"), "ns": (.2, "Same nameserver")}
DOWN = ("High", "Critical")
_P, _A, _B = (1 << 61) - 1, 1_181_783_497_276_652_981, 987_654_321_987_653
_cache, _lock, _wake, EVERY = {"sites": {}, "made": None}, threading.Lock(), threading.Event(), 6 * 3600


def init():
    with store.db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS next_names(domain TEXT PRIMARY KEY, family TEXT, state TEXT, first TEXT, last TEXT, created TEXT, registrar TEXT, fresh INTEGER DEFAULT 0, how TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS family_watch(family TEXT PRIMARY KEY, who TEXT, since TEXT, last TEXT)")


def start():
    init()
    threading.Thread(target=_loop, daemon=True).start()


# ---- the websites ----

def _signature(v):
    """MinHash with one permutation: each value goes into one of 64 boxes, the smallest of a box counts. An empty box borrows from the next."""
    if len(v) < 12:
        return []
    size = BANDS * WIDE
    box = [None] * size
    for x in v:
        y = (x * _A + _B) % _P
        n, y = y % size, y // size
        if box[n] is None or y < box[n]:
            box[n] = y
    return [next(box[(n + i) % size] for i in range(size) if box[(n + i) % size] is not None) for n in range(size)]


def _load():
    """One entry for each website, over all cases. Only profiles that changed are read again."""
    old, new = _cache["sites"], {}
    for r in store.rows("SELECT id, analysed, fingerprint, (SELECT MAX(id) FROM reviews r WHERE r.site_id=s.id) AS rev FROM sites s WHERE profile<>'{}'"):
        k = (r["id"], r["analysed"], r["fingerprint"], r["rev"])
        new[r["id"]] = old[r["id"]] if r["id"] in old and old[r["id"]]["at"] == k else _read(r["id"], k)
    _cache["sites"] = new
    return new


def _read(i, at):
    s = store.one("SELECT * FROM sites WHERE id=?", i)
    p = json.loads(s["profile"])
    k, v = p.get("keys"), profile.verified(s)
    if not k or (p.get("intel") or {}).get("trusted"):
        return {"at": at, "use": False}
    host = s["host"] if intel.shared_platform(s["host"]) else s["domain"]
    info, ty = p.get("domain_info") or {}, p.get("classification") or {}
    reg = info.get("registration") or {}
    good = v["state"] == "Rejected" or ty.get("type") == "benign"
    return {"at": at, "use": True, "id": i, "case_id": s["case_id"], "name": host, "url": s["url"], "good": good, "level": (v["score"] or {}).get("level"), "points": (v["score"] or {}).get("percent") or 0,
            "type": ty.get("type_label"), "created": (reg.get("created") or "")[:10], "seen": s["created"],
            "complaints": {(c["case_id"], c["ref"]) for c in store.rows("SELECT m.case_id, m.ref FROM site_complaints x JOIN complaints m ON m.id=x.complaint_id WHERE x.site_id=?", i)},
            "keys": {"pay": k["pay"], "contact": k["contact"], "track": k["track"], "cert": k["cert"], "icon": k["icon"], "ip": k["ip"], "ns": k["ns"], "registration": [" ".join(k["registration"])] if k.get("registration") else []},
            "text": k["sketch"], "frame": k.get("frame") or [], "msig": _signature(k["sketch"]), "fsig": _signature(k.get("frame") or []),
            "hosts": sorted({(x.get("organisation") or x.get("as_name") or x["ip"], x.get("abuse_email") or "") for x in info.get("ips", [])}), "registrar": (reg.get("registrar") or "", reg.get("abuse_email") or "")}


def _merge(l):
    """The same website in several cases is one website."""
    l.sort(key=lambda x: x["id"], reverse=True)
    out = dict(l[0])
    out["points"] = max(x["points"] for x in l)
    out["level"] = max((x["level"] for x in l), key=lambda v: ("Low", "Medium", "High", "Critical").index(v) if v in ("Low", "Medium", "High", "Critical") else -1)
    out["complaints"] = set().union(*(x["complaints"] for x in l))
    out["keys"] = {k: sorted(set().union(*(x["keys"][k] for x in l))) for k in KINDS}
    out["ids"], out["seen"] = [x["id"] for x in l], min(x["seen"] or "" for x in l)
    for k, g in (("text", "msig"), ("frame", "fsig")):
        best = next((x for x in l if x[k]), l[0])
        out[k], out[g] = best[k], best[g]
    return out


# ---- which websites belong together ----

def pairs(sites):
    """{(a, b): [(sureness, why, detail)]} of all websites that share anything."""
    found = defaultdict(list)
    for kind, (w, why) in KINDS.items():
        index = defaultdict(list)
        for n, s in enumerate(sites):
            for v in s["keys"][kind]:
                index[v].append(n)
        for v, l in index.items():
            if len(l) < 2 or len(l) > CROWD and w < .8:
                continue
            some = [(l[i], l[j]) for i in range(len(l)) for j in range(i)] if len(l) <= CROWD else list(zip(l, l[1:]))
            for a, b in some:
                found[min(a, b), max(a, b)].append((w, why, str(v).split(":", 1)[-1][:80]))
    word = defaultdict(list)
    for n, s in enumerate(sites):
        o = names.own(s["name"]) if s["name"] == rules.registrable(s["name"]) else ""
        if len(o) >= 5:
            word[o].append(n)
    for o, l in word.items():
        if 2 <= len(l) <= CROWD:
            for i in range(len(l)):
                for j in range(i):
                    found[min(l[i], l[j]), max(l[i], l[j])].append((.55, "Same name in another form", o))
    for sig, key, why, low in (("msig", "text", "Same wording", .4), ("fsig", "frame", "Same page structure", .6)):
        near = set()
        for b in range(BANDS):
            index = defaultdict(list)
            for n, s in enumerate(sites):
                if s[sig]:
                    index[tuple(s[sig][b * WIDE:b * WIDE + WIDE])].append(n)
            for l in index.values():
                if len(l) > 1:
                    near.update((l[i], l[j]) if l[i] < l[j] else (l[j], l[i]) for i in range(len(l)) for j in range(max(0, i - CROWD), i))
        for a, b in near:
            x = profile.alike(sites[a][key], sites[b][key])
            if x >= low:
                found[a, b].append((round((.25 + .65 * x) if key == "text" else .55 * x, 3), why, "%d%% alike" % round(100 * x)))
    return found


def join(count, found):
    """Kruskal: the surest connections first. Returns the groups, and the connections that hold each of them together."""
    up = list(range(count))

    def root(i):
        while up[i] != i:
            up[i] = up[up[i]]
            i = up[i]
        return i
    used = []
    sure = lambda l: 1 - math.prod(1 - w for w in {why: w for w, why, _ in sorted(l)}.values())  # each kind counts once
    for w, (a, b) in sorted(((sure(l), ab) for ab, l in found.items()), key=lambda x: (-x[0], x[1])):
        if w < JOIN:
            break
        x, y = root(a), root(b)
        if x != y:
            up[max(x, y)] = min(x, y)
            used.append((a, b, w))
    groups, held = defaultdict(list), defaultdict(list)
    for i in range(count):
        groups[root(i)].append(i)
    for a, b, w in used:
        held[root(a)].append((a, b, w))
    return groups, held


# ---- the fewest letters ----

def letters(targets, worth, most=8):
    """targets {recipient: set of websites}. Lazy greedy: a gain can only shrink, so an old value is an upper limit."""
    heap = [(-sum(worth[s] for s in v), str(k), k, 0) for k, v in targets.items() if v]
    heapq.heapify(heap)
    done, out, turn = set(), [], 0
    while heap and len(out) < most:
        gain, t, k, when = heapq.heappop(heap)
        if when == turn:
            if -gain <= 0:
                break
            out.append((k, targets[k] - done, -gain))
            done |= targets[k]
            turn += 1
        else:
            heapq.heappush(heap, (-sum(worth[s] for s in targets[k] - done), t, k, turn))
    return out


def _plan(sites):
    """Dangerous websites that no notice has gone out for yet."""
    mark = {r["site_id"]: r["state"] for r in store.rows("SELECT f.site_id, f.state FROM flagged f JOIN sites s ON s.id=f.site_id WHERE f.fingerprint=s.fingerprint")}
    live = [s for s in sites if s["level"] in DOWN and not s["good"] and not any(mark.get(i) in ("approved", "declined") for i in s["ids"])]
    worth, by = {s["name"]: s["points"] * (1 + len(s["complaints"])) for s in live}, {s["name"]: s for s in live}
    down, money, mail = defaultdict(set), defaultdict(set), {}
    for s in live:
        for (n, m), what in [(h, "Hosting provider") for h in s["hosts"]] + ([(s["registrar"], "Domain registrar")] if s["registrar"][0] else []):
            down[n, what].add(s["name"])
            mail[n, what] = m or mail.get((n, what), "")
        for v in s["keys"]["pay"]:
            t, _, x = v.partition(":")
            k = ("@" + x.split("@")[-1], "UPI provider") if t.startswith("upi") else ((x.split()[-1] if " " in x else x)[:40], "Payment account") if t else None
            if k:
                money[k].add(s["name"])
    whole = sum(worth.values()) or 1
    out = {"websites": len(live), "down": [], "money": []}
    for key, t in (("down", down), ("money", money)):
        sofar = 0
        for (n, what), got, gain in letters(t, worth):
            sofar += gain
            out[key].append({"to": n, "what": what, "mail": mail.get((n, what), ""), "sites": [{"name": x, "id": by[x]["id"], "case_id": by[x]["case_id"]} for x in sorted(got)], "reach": round(100 * sofar / whole)})
    return out


# ---- what the page shows ----

def get():
    with _lock:
        by = defaultdict(list)
        for s in _load().values():
            if s["use"]:
                by[s["name"]].append(s)
        sites = [_merge(l) for _, l in sorted(by.items())]
        state = json.dumps([[s["at"][1:], s["name"]] for s in sites]) + str(store.one("SELECT COUNT(*) n, MAX(time) t FROM flagged"))
        if _cache["made"] != state:
            bad = [s for s in sites if not s["good"]]
            found = pairs(bad)
            groups, held = join(len(bad), found)
            _cache.update(made=state, groups=[(g, held[r]) for r, g in groups.items()], found=found, bad=bad, plan=_plan(bad))
        out = [_show([_cache["bad"][i] for i in g], h) for g, h in _cache["groups"] if len(g) > 1 or _cache["bad"][g[0]]["level"] in DOWN]
        plan = _cache["plan"]
    known, watched = defaultdict(list), {r["family"]: r for r in store.rows("SELECT * FROM family_watch")}
    for r in store.rows("SELECT * FROM next_names WHERE state='registered' ORDER BY created DESC, domain"):
        known[r["family"]].append(r)
    for f in out:
        f["watch"] = watched.get(f["key"])
        f["next"] = [r for r in known[f["key"]] if r["domain"] not in {s["name"] for s in f["sites"]}]
    out.sort(key=lambda f: (len(f["sites"]) < 2, -f["complaints"], -len(f["sites"]), f["key"]))
    return {"families": out, "plan": plan}


def _show(l, held):
    l = sorted(l, key=lambda s: (s["seen"], s["name"]))
    bad, found = _cache["bad"], _cache["found"]
    own, times = Counter(names.own(s["name"]) for s in l).most_common(1)[0]
    first = min(s["name"] for s in l)
    return {"key": min((s["id"], s["name"]) for s in l)[1], "name": own if times > 1 and len(own) > 3 else first if len(l) == 1 else "%s and %d more" % (max(l, key=lambda s: (len(s["complaints"]), s["points"]))["name"], len(l) - 1), "complaints": len(set().union(*(s["complaints"] for s in l))),
            "level": max((s["level"] or "" for s in l), key=lambda v: ("", "Low", "Medium", "High", "Critical").index(v)),
            "sites": [{"id": s["id"], "case_id": s["case_id"], "name": s["name"], "level": s["level"], "type": s["type"], "created": s["created"], "complaints": len(s["complaints"])} for s in l],
            "why": [{"a": bad[a]["name"], "b": bad[b]["name"], "percent": round(100 * w), "by": [{"why": y, "detail": d} for _, y, d in sorted(found[a, b], reverse=True)]} for a, b, w in held]}


def family(key):
    f = next((f for f in get()["families"] if f["key"] == key or key in {s["name"] for s in f["sites"]}), None)
    if not f:
        raise KeyError("Not found")
    return f


def ends():
    """Endings used by the dangerous websites of this office."""
    c = Counter(s["name"].partition(".")[2] for s in _cache.get("bad", []) if s["level"] in DOWN)
    return {k: v / c.total() for k, v in c.items()} if c else {}


def following(key, most=40):
    f = family(key)
    known = [s["name"] for s in f["sites"] if not intel.shared_platform(s["name"])]
    if known and all(n.endswith(".test") for n in known):  # practice: never point at a real website of a stranger
        got = [g for g in names.predict(known, most * 10, {"test": 1}) if g["domain"].endswith(".test")][:most]
    else:
        got = names.predict(known, most, ends())
    state = {r["domain"]: r for r in store.rows("SELECT * FROM next_names")}
    for g in got:
        r = state.get(g["domain"]) or {}
        g.update(state=r.get("state") or "", last=r.get("last"), created=r.get("created"), registrar=r.get("registrar"), listed=sorted({x["status"] for x in intel.find("domain", g["domain"])}))
    return {"family": f["key"], "names": got}


# ---- does a name exist? ----

def exists(name):
    """registered, free, or unknown. One question to the public name service; the website itself is not opened."""
    if name.endswith(".test"):
        return "registered" if name in config.demo_hosts() else "free"
    import dns.exception
    import dns.resolver
    for servers in (None, ["1.1.1.1", "8.8.8.8"]):
        try:
            r = dns.resolver.Resolver(configure=not servers)
            r.lifetime = 5
            if servers:
                r.nameservers = servers
            r.resolve(name, "NS", raise_on_no_answer=False)
            return "registered"
        except dns.resolver.NXDOMAIN:
            return "free"
        except (dns.exception.DNSException, OSError):
            continue
    return "unknown"


def _since(name):
    """Day of registration and registrar, from the public register."""
    try:
        reg = profile.look_up(name).get("registration") or {}
        return (reg.get("created") or "")[:10], reg.get("registrar") or ""
    except Exception:
        return "", ""


def check(key, who, most=40, watch=False):
    todo = following(key, most)["names"]
    old = {r["domain"]: r["state"] for r in store.rows("SELECT domain, state FROM next_names")}
    with ThreadPoolExecutor(12) as pool:
        state = dict(zip((t["domain"] for t in todo), pool.map(exists, (t["domain"] for t in todo))))
    new = [d for d, s in state.items() if s == "registered" and old.get(d) != "registered"]
    with ThreadPoolExecutor(3) as pool:
        since = dict(zip(new, pool.map(_since, new[:12])))
    now = store.now()
    with store.db() as c:
        for t in todo:
            d, s = t["domain"], state[t["domain"]]
            c.execute("INSERT INTO next_names(domain,family,state,first,last,created,registrar,fresh,how) VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(domain) DO UPDATE SET family=excluded.family,state=CASE WHEN excluded.state='unknown' THEN state ELSE excluded.state END,last=excluded.last,"
                      "created=COALESCE(NULLIF(excluded.created,''),created),registrar=COALESCE(NULLIF(excluded.registrar,''),registrar),fresh=MAX(fresh,excluded.fresh)",
                      (d, key, s, now, now, *since.get(d, ("", "")), int(watch and d in new and old.get(d) == "free"), t["how"]))
        c.execute("UPDATE family_watch SET last=? WHERE family=?", (now, key))
    store.system_log("next_names_checked", {"family": key, "names": len(todo), "registered": [d for d, s in state.items() if s == "registered"], "by": who})
    return following(key, most)


def watch(key, on, who):
    key = family(key)["key"]
    if on:
        store.run("INSERT OR IGNORE INTO family_watch(family,who,since) VALUES(?,?,?)", key, who, store.now())
        _wake.set()
    else:
        store.run("DELETE FROM family_watch WHERE family=?", key)
    store.system_log("family_watch_on" if on else "family_watch_off", {"family": key, "by": who})


def seen(key):
    store.run("UPDATE next_names SET fresh=0 WHERE family=?", key)


def fresh():
    return store.one("SELECT COUNT(*) AS n FROM next_names WHERE fresh=1")["n"]


def _loop():
    while True:
        _wake.wait(120)
        _wake.clear()
        for w in store.rows("SELECT * FROM family_watch"):
            if w["last"] and time.time() - _stamp(w["last"]) < EVERY:
                continue
            try:
                check(w["family"], "watch", watch=True)
            except KeyError:  # the family has another first website now, or is gone
                store.run("UPDATE family_watch SET last=? WHERE family=?", store.now(), w["family"])
            except Exception as e:
                print("families:", repr(e), flush=True)


def _stamp(t):
    from datetime import datetime
    return datetime.fromisoformat(t).timestamp()
