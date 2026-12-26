"""Correlation inside a case: exact links through shared identifiers.

correlation.txt in the project was empty, so this implements only the part that needs no further decisions: two sources are
linked when the same normalised identifier occurs in both, and identifiers are linked when they stand in the same record.
Very common values are set aside so they cannot join unrelated people, and identifiers that belong to the complainant are left out.
Websites are connected separately, by infrastructure, payment, contact and text (profile.relations). See CORRELATION_RESEARCH.md.
"""
from collections import defaultdict

from . import store, tuning

STRONG = {"phone", "upi", "email", "bank_account", "aadhaar", "pan", "imei", "crypto_wallet", "card", "url", "utr", "passport", "voter_id", "vehicle", "gstin", "file_hash", "mac"}
MEDIUM = {"domain", "ip", "social", "apk", "cin"}
COMMON = {"gmail.com", "google.com", "yahoo.com", "outlook.com", "hotmail.com", "facebook.com", "instagram.com", "youtube.com", "whatsapp.com", "wa.me", "t.me",
          "x.com", "twitter.com", "rediffmail.com", "play.google.com", "127.0.0.1", "0.0.0.0", "8.8.8.8", "1.1.1.1", "linkedin.com"}
HUB = 25  # an identifier found next to more than this many others is a hub, not a link


def believed(typ, es, elsewhere):
    """Weight of the kind of identifier times how surely it was read, taken from the second-best source: both readings must be right."""
    w = tuning.get()["links"]
    base = w["pay"] if typ in ("upi", "bank_account", "crypto_wallet", "gstin") else w["contact"] if typ in STRONG else w["record"]
    best = {}
    for e in es:
        best[e["source_id"]] = max(best.get(e["source_id"], 0), e["confidence"])
    read = sorted(best.values(), reverse=True)
    return min(99, round(base * (read[1] if len(read) > 1 else read[0])))


def links(case_id):
    least = tuning.get()["limits"]["ident"] / 100
    ents = store.rows("SELECT e.*, s.name AS source, s.kind FROM entities e JOIN sources s ON s.id=e.source_id WHERE e.case_id=? AND e.confidence>=? AND e.role<>'complainant'", case_id, least)
    ents = [e for e in ents if e["type"] in STRONG | MEDIUM]
    where, record = defaultdict(list), defaultdict(set)
    for e in ents:
        k = (e["type"], e["value"])
        where[k].append(e)
        record[(e["source_id"], e["tbl"] if e["kind"] != "capture" else "", e["row"])].add(k)
    near = defaultdict(set)
    for ks in record.values():
        for k in ks:
            near[k] |= ks - {k}
    aside = {k: "very common value" for k in where if k[1] in COMMON}
    aside.update({k: "appears next to %d other identifiers" % len(near[k]) for k in where if len(near[k]) > HUB and k not in aside})

    other = defaultdict(set)
    for r in store.rows("SELECT DISTINCT e.type, e.value, c.title FROM entities e JOIN cases c ON c.id=e.case_id WHERE e.case_id<>? AND e.confidence>=?", case_id, least):
        other[(r["type"], r["value"])].add(r["title"])

    shared = []
    for k, es in where.items():
        srcs = sorted({e["source_id"] for e in es})
        if len(srcs) > 1 or other.get(k):
            shared.append({"type": k[0], "value": k[1], "strength": "strong" if k[0] in STRONG else "medium", "sources": srcs, "count": len(es), "confidence": believed(k[0], es, other.get(k)),
                           "other_cases": sorted(other.get(k, [])), "set_aside": aside.get(k),
                           "places": [{"source": e["source"], "table": e["tbl"], "row": e["row"], "column": e["col"]} for e in es[:12]]})
    shared.sort(key=lambda s: (bool(s["set_aside"]), s["strength"] != "strong", -len(s["sources"]), -s["count"], s["value"]))

    parent = {k: k for k in where if k not in aside}

    def root(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k
    for ks in record.values():
        ks = [k for k in ks if k in parent]
        for k in ks[1:]:
            parent[root(k)] = root(ks[0])
    comp = defaultdict(list)
    for k in parent:
        comp[root(k)].append(k)
    groups = []
    for ks in comp.values():
        srcs = sorted({e["source_id"] for k in ks for e in where[k]})
        if len(srcs) > 1:
            groups.append({"sources": srcs, "size": len(ks), "members": [{"type": t, "value": v, "sources": sorted({e["source_id"] for e in where[(t, v)]})}
                           for t, v in sorted(ks, key=lambda k: (-len({e["source_id"] for e in where[k]}), k))][:60]})
    groups.sort(key=lambda g: (-len(g["sources"]), -g["size"]))
    names = {s["id"]: s["name"] for s in store.rows("SELECT id,name FROM sources WHERE case_id=?", case_id)}
    return {"shared": shared[:300], "groups": groups[:30], "sources": names}
