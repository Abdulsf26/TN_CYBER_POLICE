"""Red-flag percentage and risk score of a website.

Two different questions, two different figures:
  red-flag percentage  = red flags found / criteria that could be checked. Every criterion counts the same.
  weighted risk score  = how strong the evidence is, 0 to 100. Three methods, chosen on the Rules page:

    evidence (usual)  points of a flag = weight x confidence x severity
                      Flags that describe the same fact form a family (a fake bank page has a foreign brand, a false identity
                      and a look-alike name). The strongest counts in full, each further one a set share of the one before.
                      score = 100 x (1 - e^(-points / scale)). Every new fact adds less than the last, and a criterion that
                      was checked and found clean does not make strong evidence weaker.
    share             points found / points possible. Easy to explain, but 5 grave flags among 40 criteria look harmless.
    highest           the strongest family alone. For triage of very short lists.

The level comes from the score, and can be raised by a flag with a minimum level (a blacklist hit is never "Low").
A flag rejected by an officer counts as absent; one confirmed by an officer counts with full confidence.
"""
import math

METHODS = {"evidence": "Evidence adds up (recommended)", "share": "Share of the possible points", "highest": "Strongest evidence only"}


def score(k, flags, rejected=(), group=None, confirmed=()):
    s = k["scoring"]
    use = [f for f in flags if f["state"] != "na" and (not group or f["group"] == group)]
    hits = [f for f in use if f["state"] == "hit" and f["id"] not in rejected]
    sure = lambda f: 100 if f["id"] in confirmed else f.get("confidence") or 100
    points = lambda f: f["weight"] * sure(f) / 100 * f.get("severity", 100) / 100
    family = {f["id"]: f.get("family") or f["id"] for f in k["flags"]}
    # what each flag adds, strongest of its family first
    fam, adds = {}, {}
    for f in sorted(hits, key=lambda f: (-points(f), f["id"])):
        n = fam.setdefault(family.get(f["id"], f["id"]), [])
        adds[f["id"]] = points(f) * (s["repeat"] / 100) ** len(n)
        n.append(f["id"])
    most = sum(f["weight"] for f in use)
    if s["method"] == "share":
        adds = {f["id"]: points(f) for f in hits}
        got = sum(adds.values())
        pc = 100 * got / most if most else 0
    else:
        if s["method"] == "highest" and fam:
            best = max(fam.values(), key=lambda n: sum(adds[i] for i in n))
            adds = {i: v if i in best else 0 for i, v in adds.items()}
        got = sum(adds.values())
        pc = 100 * (1 - math.exp(-got / s["scale"]))
    pc = min(99, round(pc))  # never certain
    names = [x["name"] for x in k["levels"]]
    base = lvl = max(i for i, x in enumerate(k["levels"]) if pc >= x["from"])
    raised = [f for f in hits if f.get("min_level") and names.index(f["min_level"]) > lvl and sure(f) >= 50] if not group else []
    if raised:
        lvl = max(names.index(f["min_level"]) for f in raised)
    asked = sum(f["weight"] for f in flags if not group or f["group"] == group)
    out = {"flags": len(hits), "applicable": len(use), "criteria": sum(not group or f["group"] == group for f in flags), "flag_percent": round(100 * len(hits) / len(use)) if use else 0,
           "points": round(got, 1), "possible": most, "percent": pc, "method": s["method"], "scale": s["scale"],
           "confidence": round(sum(f["weight"] * sure(f) for f in hits) / sum(f["weight"] for f in hits)) if sum(f["weight"] for f in hits) else None,
           "checked": round(100 * most / asked) if asked else 0, "level": names[lvl], "base_level": names[base], "raised_by": [f["label"] for f in raised if f["min_level"] == names[lvl]],
           "adds": {i: round(v, 1) for i, v in adds.items()}, "share": {i: round(100 * v / got) for i, v in adds.items()} if got else {}}
    if not group:
        out["groups"] = {}
        for g in dict.fromkeys(f["group"] for f in flags):
            of, here = [f for f in use if f["group"] == g], [f for f in hits if f["group"] == g]
            out["groups"][g] = {"flags": len(here), "applicable": len(of), "criteria": sum(f["group"] == g for f in flags), "flag_percent": round(100 * len(here) / len(of)) if of else 0, "points": round(sum(adds[f["id"]] for f in here), 1)}
    return out


def check(k):
    s = k.get("scoring")
    if not isinstance(s, dict) or s.get("method") not in METHODS:
        raise ValueError("Choose one of the scoring methods.")
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    if not num(s.get("scale")) or not 5 <= s["scale"] <= 200:
        raise ValueError("Points for a high score: enter a number from 5 to 200.")
    if not num(s.get("repeat")) or not 0 <= s["repeat"] <= 100:
        raise ValueError("Further flags about the same fact: enter 0 to 100 percent.")


def preview(k):
    """What would change if these rules were saved? Nothing is stored. Flags keep their evidence; only the arithmetic is new."""
    import json
    from . import profile, store
    by, out, moved, right = {f["id"]: f for f in k["flags"]}, {}, [], [0, 0, 0]
    danger = ("High", "Critical")
    for s in store.rows("SELECT * FROM sites WHERE profile<>'{}' ORDER BY id DESC LIMIT 5000"):
        p = json.loads(s["profile"])
        if not p.get("score"):
            continue
        fl = [{**f, "weight": by[f["id"]]["weight"], "min_level": by[f["id"]].get("min_level")} for f in p["flags"] if f["id"] in by and by[f["id"]]["enabled"]]
        v = profile.verified(s)
        marks = v["review"]["flags"] if v["current"] else {}
        new = score(k, fl, [i for i, m in marks.items() if m == "rejected"], confirmed=[i for i, m in marks.items() if m == "confirmed"])
        a, b = v["score"]["level"], new["level"]
        out.setdefault(a, 0), out.setdefault(b, 0)
        moved.append({"site_id": s["id"], "case_id": s["case_id"], "url": s["url"], "old": a, "new": b, "old_score": v["score"]["percent"], "new_score": new["percent"]})
        if v["current"] and v["state"] in ("Confirmed", "Rejected"):
            bad = v["state"] == "Confirmed" and v["review"]["website_type"] != "benign"
            right[0] += 1
            right[1] += (a in danger) == bad
            right[2] += (b in danger) == bad
    names = [x["name"] for x in k["levels"]]
    return {"sites": len(moved), "levels": [{"level": n, "old": sum(m["old"] == n for m in moved), "new": sum(m["new"] == n for m in moved)} for n in names],
            "changed": [m for m in moved if m["old"] != m["new"]][:100], "decided": right[0], "right_old": right[1], "right_new": right[2]}
