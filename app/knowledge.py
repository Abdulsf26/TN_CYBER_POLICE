"""Rules and scoring as data: flags, weights, categories, brands, gateways, risk levels and notice templates.

The defaults ship with the app. Changes made on the 'Rules and scoring' page are kept in data/knowledge.json, so new
categories, flags and payment indicators need no change to the program. Every analysis records the version it used.
"""
import hashlib
import json
import re

from . import config, scoring, store

DEFAULT = config.ROOT / "app" / "defaults" / "knowledge.json"
OWN = config.DATA / "knowledge.json"
GROUPS = {"domain": "Domain and infrastructure", "content": "Website content", "payment": "Payment", "intelligence": "Intelligence"}
_cache = [None, None]


def get():
    p = OWN if OWN.exists() else DEFAULT
    key = (str(p), p.stat().st_mtime_ns)
    if _cache[0] != key:
        k = json.loads(p.read_text(encoding="utf-8"))
        if "scoring" not in k:  # rules saved by an earlier version keep the arithmetic they were made for
            base = json.loads(DEFAULT.read_text(encoding="utf-8"))
            fam = {f["id"]: f.get("family") for f in base["flags"]}
            k["scoring"], k["gateway_list"] = {**base["scoring"], "method": "share"}, base["gateway_list"]
            k["flags"] = [{**f, "family": fam[f["id"]]} if fam.get(f["id"]) else f for f in k["flags"]]
        k["id"] = hashlib.sha256(json.dumps(k, sort_keys=True).encode()).hexdigest()[:12]
        _cache[:] = [key, k]
    return _cache[1]


def _regex(rx, where):
    if not isinstance(rx, str) or not rx or len(rx) > 1000:
        raise ValueError("%s: a search pattern is empty or too long." % where)
    if re.search(r"\([^()]*[+*][^()]*\)[+*]", rx):
        raise ValueError("%s: nested repeats such as (a+)+ can freeze the app and are not allowed." % where)
    try:
        re.compile(rx, re.I)
    except re.error as e:
        raise ValueError("%s: the search pattern is not valid (%s)." % (where, e))


def check(k):
    """Raise a clear error instead of accepting a configuration the engine cannot use."""
    base = json.loads(DEFAULT.read_text(encoding="utf-8"))
    for key, v in base.items():
        if not isinstance(k.get(key), type(v)):
            raise ValueError("The part '%s' is missing or has the wrong form." % key)
    names = [x["name"] for x in k["levels"]]
    if names != ["Low", "Medium", "High", "Critical"]:
        raise ValueError("The levels must stay Low, Medium, High, Critical.")
    at = [x["from"] for x in k["levels"]]
    if at[0] != 0 or any(not isinstance(x, (int, float)) for x in at) or sorted(set(at)) != at or at[-1] > 100:
        raise ValueError("The level limits must start at 0, rise, and stay within 100.")
    if set(k["actions"]) != set(names) or any(a not in ("Monitor", "Verify", "Block", "Notice", "Other") for a in k["actions"].values()):
        raise ValueError("Each level needs one action: Monitor, Verify, Block, Notice or Other.")
    scoring.check(k)
    built_in = {f["id"] for f in base["flags"]}
    seen = set()
    for f in k["flags"]:
        where = "Flag '%s'" % f.get("id")
        if not re.fullmatch(r"[a-z0-9_]{2,40}", str(f.get("id"))) or f["id"] in seen:
            raise ValueError(where + ": the id must be unique and use small letters, digits and _.")
        seen.add(f["id"])
        if f.get("group") not in GROUPS or not str(f.get("label", "")).strip():
            raise ValueError(where + ": a group and a label are needed.")
        if isinstance(f.get("weight"), bool) or not isinstance(f.get("weight"), (int, float)) or not 0 <= f["weight"] <= 100:
            raise ValueError(where + ": the weight must be between 0 and 100.")
        if f.get("family") is not None and not re.fullmatch(r"[a-z0-9_]{2,40}", str(f["family"])):
            raise ValueError(where + ": the family needs small letters, digits and _.")
        if f.get("min_level") not in (None, *names):
            raise ValueError(where + ": unknown minimum level.")
        if f["id"] not in built_in and not f.get("keywords"):
            raise ValueError(where + ": a new flag needs at least one keyword pattern.")
        for w in f.get("keywords", []):
            if w.get("in") not in ("page", "complaint", "url", "payment", "any"):
                raise ValueError(where + ": 'in' must be page, complaint, url, payment or any.")
            _regex(w.get("re"), where)
    if built_in - seen:
        raise ValueError("Built-in flags cannot be deleted, only switched off: " + ", ".join(sorted(built_in - seen)))
    for part in ("website_types", "fraud_types"):
        ids = [t.get("id") for t in k[part]]
        if len(set(ids)) != len(ids) or any(not re.fullmatch(r"[a-z0-9_]{2,40}", str(i)) for i in ids):
            raise ValueError("Each category needs its own id (small letters, digits and _).")
        for t in k[part]:
            if not str(t.get("label", "")).strip():
                raise ValueError("Category '%s' has no label." % t["id"])
            for s in t.setdefault("signals", []):
                if not isinstance(s.get("w"), (int, float)):
                    raise ValueError("Category '%s': each signal needs a weight 'w'." % t["id"])
                if "re" in s:
                    _regex(s["re"], "Category '%s'" % t["id"])
        for i in ("benign", "undetermined", "other") if part == "website_types" else ("other",):
            if i not in ids:
                raise ValueError("The category '%s' must stay." % i)
    for t in k["website_types"]:
        t.setdefault("legal", []), t.setdefault("justification", ""), t.setdefault("fraud", "other")
    for b in k["brands"]:
        _regex(b["match"], "Brand '%s'" % b.get("name"))
    for m in k["payment_modes"]:
        _regex(m["re"], "Payment mode '%s'" % m.get("name"))


def save(k):
    k = {x: v for x, v in k.items() if x != "id"}
    check(k)
    old = get()
    k["version"] = old["version"] + 1
    tmp = OWN.with_suffix(".tmp")
    tmp.write_text(json.dumps(k, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(OWN)
    store.system_log("rules_changed", {"from": old["id"], "to": get()["id"], "version": k["version"]})
    return get()


def reset():
    v = get()["version"]
    k = json.loads(DEFAULT.read_text(encoding="utf-8"))
    k["version"] = v
    return save(k)
