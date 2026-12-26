"""What officers teach the classification engine.

Every decision becomes a lesson: the signs of that moment, what the engine said, what the officer decided. The learned
state is always calculated again from all lessons that are switched on, so a lesson that is switched off is fully gone.
Steps follow AROW: a sign never judged before moves easily, one confirmed often hardly moves. NOTES.txt, chapters 1C, 3, 4.
"""
import json
import math

from . import engine, knowledge, store, tuning

USUAL = {"on": True, "speed": 100, "most": 70}
NAMES = {"speed": ("Speed of learning", 25, 200), "most": ("How much of its points a sign can lose at most", 10, 90)}
FIRM_MOST = .25    # records (blacklist, earlier police action) can lose at most this share
FOLDS = 5
ENOUGH = 8         # lessons needed before old results are used to test the learned state


def settings():
    return {**USUAL, **store.get_setting("learning", {})}


def save(b):
    new = settings()
    if "on" in b:
        new["on"] = bool(b["on"])
    for k, (name, low, high) in NAMES.items():
        if k in b:
            new[k] = tuning._number(b[k], name, low, high)
    store.set_setting("learning", new)
    store.system_log("learning_changed", new)
    rebuild()


# ---- lessons ----

def groups_of(profile, domain):
    """What makes two websites the work of one operator. They count together less than separate ones."""
    k = profile.get("keys") or {}
    return ["domain:" + domain] + [x for kind in ("pay", "contact", "track", "cert") for x in k.get(kind, [])][:40]


def record(site, profile, review_id, decision, ty, flags):
    """Keep a decision as a lesson. A later decision on the same website replaces the earlier one."""
    cls = profile.get("classification") or {}
    store.run("UPDATE lessons SET state='replaced' WHERE site_id=? AND state='on'", site["id"])
    if decision == "further" or not cls.get("signs"):
        rebuild()
        return None
    harmful = decision != "benign" and ty != "benign"
    right = None if decision == "reject" or not harmful else ty
    before = state()
    said = cls["type"]
    store.run("INSERT INTO lessons(review_id,site_id,time,who,url,said,right,harmful,decision,signs,flags,groups,state) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,'on')", review_id, site["id"], store.now(), store.actor() or "unknown", site["url"], said, right,
              int(harmful), decision, json.dumps(cls["signs"]), json.dumps({"hit": [f["id"] for f in profile.get("flags") or [] if f["state"] == "hit"], "marks": flags, "sketch": (profile.get("keys") or {}).get("sketch", []), "words": (profile.get("keys") or {}).get("words", [])}), json.dumps(groups_of(profile, site["domain"])))
    return summary(before, rebuild(), cls, right, harmful)


def summary(old, new, cls, right, harmful):
    """What this one decision changed, for the officer."""
    say = {s["k"]: (s["say"], src) for src, l in cls["signs"].items() for s in l if s["k"]}
    out = []
    if not new["used"]:
        return {"changed": [], "used": False, "why": new["why"]}
    label = {t["id"]: t["label"] for t in knowledge.get()["website_types"]}
    for k, (text, src) in say.items():
        a, b = (x["signs"].get(k, {"h": 0, "t": {}}) for x in (old, new))
        d = {**{ty: b["t"].get(ty, 0) - a["t"].get(ty, 0) for ty in {*a["t"], *b["t"]}}, "harmful": b["h"] - a["h"]}
        for ty, x in d.items():
            if abs(x) >= .03:
                out.append({"sign": text, "input": engine.INPUTS[src][0], "for": label.get(ty, "Harmful"), "change": round(x, 2)})
    out.sort(key=lambda x: -abs(x["change"]))
    return {"changed": out[:12], "used": True, "why": new["why"]}


def lessons():
    rows = store.rows("SELECT * FROM lessons WHERE state='on' ORDER BY id")
    seen, out = {}, []
    for r in rows:
        g = json.loads(r["groups"])
        n = max((seen.get(x, 0) for x in g), default=0)
        for x in g:
            seen[x] = seen.get(x, 0) + 1
        # what came from earlier decisions is left out: it would hide the mistake that is to be learned from
        out.append({**r, "signs": {k: [s for s in v if not (s["k"] or "").startswith(("decided:", "like:", "memory:"))] for k, v in json.loads(r["signs"]).items()}, "flags": json.loads(r["flags"]), "groups": g, "weight": 1 / (1 + n)})
    return out


# ---- memory: pages that share telling words with pages an officer has judged ----

def words_of(text):
    return sorted({w for w in engine.tokens(text, 500) if " " not in w})[:250]


def recall(words, past):
    """past: [(words, type or None, harmful, weight)]. Rare words count more. Returns signs for the input 'similar'.

    This is how words are learned that no list and no model contains."""
    mine, n = set(words), len(past)
    if len(mine) < 5 or not n:
        return []
    df = {}
    for w, *_ in past:
        for x in w:
            df[x] = df.get(x, 0) + 1
    rare = lambda x: math.log(1 + (n + 5) / (df.get(x, 0) + 1)) ** 2
    size = lambda w: math.sqrt(sum(rare(x) for x in w)) or 1
    a, near = size(mine), []
    for w, ty, harmful, weight, no in past:
        both = mine & set(w)
        if len(both) >= 3:
            q = sum(rare(x) for x in both) / a / size(w) * weight
            if q >= .08:
                near.append((q, ty if harmful else "benign", both, no))
    near.sort(key=lambda x: -x[0])
    out = {}
    against = {}
    for q, ty, both, no in near[:7]:
        if no:  # what the engine said there was wrong
            a_ = against.setdefault(no, [0, 0, set()])
            a_[0], a_[1], a_[2] = a_[0] + q, a_[1] + 1, a_[2] | both
        if ty is None:  # rejected, without saying what it is
            continue
        o = out.setdefault(ty, [0, 0, set()])
        o[0], o[1], o[2] = o[0] + q, o[1] + 1, o[2] | both
    signs, label = [], {t["id"]: t["label"] for t in knowledge.get()["website_types"]}
    for ty, (q, k, both) in out.items():
        some = ", ".join(sorted(both, key=lambda x: -rare(x))[:4])
        good = ty == "benign"
        name = label.get(ty, ty)
        signs.append({"k": "memory:%s" % ty, "say": "Shares words with %d decided page%s (%s): %s" % (k, "" if k == 1 else "s", name, some), "h": round((-1.6 if good else .8) * min(1, 1.6 * q), 3), "t": {} if good or not ty else {ty: round(3 * min(1, 1.6 * q), 3)}})
    for ty, (q, k, both) in against.items():
        signs.append({"k": "memory:not:%s" % ty, "say": "Shares words with %d page%s where an officer said it is not this type (%s): %s" % (k, "" if k == 1 else "s", label.get(ty, ty), ", ".join(sorted(both, key=lambda x: -rare(x))[:4])), "h": 0, "t": {ty: -round(1.5 * min(1, 1.6 * q), 3)}})
    return signs


def remembered(ls):
    return [(l["flags"]["words"], l["right"], bool(l["harmful"]), l["weight"] ** .5, l["said"] if l["said"] != l["right"] and l["said"] not in ("benign", "undetermined") else None) for l in ls if l["flags"].get("words")]


def memory():
    return remembered(lessons()[-400:]) if active() else []


# ---- learning ----

def firm(key):
    return bool(key) and (key.startswith("flag:") and key[5:] in engine.FIRM or key.startswith(("decided:", "names:")))


def fixed(key):
    return not key or key.startswith(("decided:", "memory:"))  # an officer's own decision is no guess to be corrected


def teach(ls, cfg):
    """Replay all lessons in order and return the learned state."""
    st, sure = {"signs": {}, "trust": {}}, {}
    votes, harm, flags = {}, {}, {}
    ids = [t["id"] for t in knowledge.get()["website_types"] if t["id"] not in engine.UNSCORED]
    speed = cfg["speed"] / 100

    def move(s, ty, x, cap):
        """Change one weight. Lowering is limited to a share of the usual points, raising to 1.5 points."""
        d = st["signs"].setdefault(s["k"], {"h": 0, "t": {}, "n": 0})
        base = s["h"] if ty is None else s["t"].get(ty, 0)
        now = (d["h"] if ty is None else d["t"].get(ty, 0)) + x
        low = -(cap * abs(base)) if abs(base) > .02 else 0 if x < 0 else -1.5
        now = round(max(low, min(1.5, now)), 4)
        if ty is None:
            d["h"] = now
        else:
            d["t"][ty] = now

    def step(l, parts, ty_wrong, ty_right, loss):
        """One AROW step. parts: [(sign, share of the mistake)]; the penalty falls on the signs in proportion to their share."""
        r = 1.0
        v = sum(sure.get((s["k"], ty_wrong), 1) * x * x for s, x in parts)
        beta = 1 / (v + r)
        for s, x in parts:
            q = sure.get((s["k"], ty_wrong), 1)
            yield s, min(.5, speed * l["weight"] * loss * beta * q * x)  # one lesson never turns a sign round
            sure[(s["k"], ty_wrong)] = max(.1, q - l["weight"] * beta * q * q * x * x)

    for l in ls:
        flat = [s for src in engine.INPUTS for s in l["signs"].get(src, [])]
        res = engine.score(l["signs"], st)
        # harmful or not
        y = 1 if l["harmful"] else -1
        told = l["decision"] != "reject"  # a rejection does not say whether the website is harmful
        loss = max(0, 1 - y * res["H"]) if told else 0
        pushed = [(s, abs(engine.points(s, st)[0])) for s in flat if not fixed(s["k"]) and (engine.points(s, st)[0]) * -y > .02]
        if loss and pushed:
            top = max(x for _, x in pushed)
            for s, x in list(step(l, [(s, x / top) for s, x in pushed], None, None, min(loss, 3))):
                move(s, None, y * x, FIRM_MOST if firm(s["k"]) else cfg["most"] / 100)
        elif told and not loss:
            for s in flat:
                if s["k"] and s["h"] * y > 0:
                    sure[(s["k"], None)] = max(.1, sure.get((s["k"], None), 1) * (1 - .25 * l["weight"]))
        # which type
        S = res["S"]
        order = sorted(ids, key=lambda t: -S.get(t, 0))
        right = l["right"] if l["right"] in ids else None
        wrong = next((t for t in order if t != right), None) if right else l["said"] if l["decision"] in ("reject", "modify") and l["said"] in ids else None
        if wrong and l["harmful"]:
            # a result that was right asks for less: only a narrow lead is widened
            want = 1 if not right or S.get(right, 0) < S.get(wrong, 0) else .4
            loss = max(0, want - (S.get(right, 0) - S.get(wrong, 0))) if right else 1
            lead = lambda s: engine.points(s, st)[1].get(wrong, 0) - (engine.points(s, st)[1].get(right, 0) if right else 0)
            led = [(s, lead(s)) for s in flat if not fixed(s["k"]) and lead(s) > .02]
            taken = 0
            if loss and led:
                top = max(x for _, x in led)
                for s, x in list(step(l, [(s, x / top) for s, x in led], wrong, right, min(loss, 3))):
                    move(s, wrong, -x, cfg["most"] / 100)
                    taken += x
            if loss and right:
                # the right type gains what the wrong one lost, on the signs that are specific to this page
                own = [s for src in ("words", "forms", "url", "payment", "content") for s in l["signs"].get(src, []) if not fixed(s["k"]) and not s["k"].startswith("flag:")][:24]
                fit = [s for s in own if engine.points(s, st)[1].get(right, 0) > .02]  # signs that already lean this way
                own, part = (fit, 1) if fit else ([s for s in own if s["k"].split(":")[0] in ("url", "name", "words", "asks", "shows")], .5)
                free = [(s, sure.get((s["k"], right), 1)) for s in own]
                total = sum(q for _, q in free)
                give = part * max(taken, .5 * speed * l["weight"] * min(loss, 3))
                for s, q in free:  # most on the signs nobody has judged yet
                    move(s, right, min(.5, give * q / total), 1)
                    sure[(s["k"], right)] = max(.1, q * (1 - .3 * l["weight"] * q))
            if not loss:
                for s in flat:
                    if s["k"] and s["t"].get(right, 0) > .02:
                        sure[(s["k"], right)] = max(.1, sure.get((s["k"], right), 1) * (1 - .25 * l["weight"]))
        # was each input right?
        for src, p in engine.score(l["signs"])["parts"].items():
            v, vh = votes.setdefault(src, [0, 0]), harm.setdefault(src, [0, 0])
            t = max(p["t"], key=p["t"].get) if p["t"] else None
            if t and p["t"][t] >= .5 and l["harmful"] and right:
                v[t != right] += l["weight"]
            if told and abs(p["h"]) >= .4:
                vh[(p["h"] > 0) != bool(l["harmful"])] += l["weight"]
        # red flags: an explicit mark counts in full; a flag on a genuine website counts half against it
        for f in l["flags"]["hit"]:
            m = l["flags"]["marks"].get(f)
            q = flags.setdefault(f, [0, 0])
            if m:
                q[m == "rejected"] += l["weight"]
            elif not l["harmful"]:
                q[1] += .5 * l["weight"]
        for s in flat:
            if s["k"] in st["signs"]:
                st["signs"][s["k"]]["n"] += 1
                st["signs"][s["k"]]["say"] = s["say"]
    # an input is compared with the others: better than their average counts more, worse counts less
    share = lambda v, usual: (v[0] + 8 * usual) / (v[0] + v[1] + 8)
    good, bad = sum(v[0] for v in votes.values()), sum(v[1] for v in votes.values())
    usual = good / (good + bad) if good + bad else 0
    if usual:
        st["trust"] = {src: round(1 + (max(.6, min(1.25, share(v, usual) / usual)) - 1) * sum(v) / (sum(v) + 8), 3) for src, v in votes.items()}  # few votes, small change
    # harmful or not: if an input was wrong too often it counts less, also when all of them were wrong
    st["trust_harm"] = {src: round(max(.5, min(1.15, share(v, .85) / .85)), 3) for src, v in harm.items() if v[0] + v[1]}
    # confidence of a red flag: its usual figure counts like 6 judged websites
    st["flags"] = {f: round(max(.75 if f in engine.FIRM else .3, min(1.25, (good + 6 * .8) / (good + bad + 6) / .8)), 3) for f, (good, bad) in flags.items()}
    st["votes"] = {k: [round(votes[k][n] + harm[k][n], 1) for n in (0, 1)] for k in votes}
    st["signs"] = {k: d for k, d in st["signs"].items() if abs(d["h"]) >= .01 or any(abs(x) >= .01 for x in d["t"].values())}
    return st


def right_(l, st, ids):
    """Would the engine agree with the officer?"""
    r = engine.score(l["signs"], st)
    ty = engine.decide(r, ids, True)[0]
    if not l["harmful"]:
        return r["harm"] < .5
    return ty == l["right"] if l["right"] in ids else ty != l["said"]


def check(ls, cfg):
    """Every lesson is judged by a state that has not seen it, nor another website of the same operator."""
    ids = [t["id"] for t in knowledge.get()["website_types"] if t["id"] not in engine.UNSCORED]
    team, of = {}, []
    for i, l in enumerate(ls):  # join websites that share an identifier
        mine = {team[g] for g in l["groups"] if g in team}
        n = min(mine, default=i)
        for g, x in list(team.items()):
            if x in mine:
                team[g] = n
        for g in l["groups"]:
            team[g] = n
    of = [team[l["groups"][0]] for l in ls]
    lots = {t: n % FOLDS for n, t in enumerate(sorted(set(of)))}
    if len(lots) < 2:
        return None
    before = after = 0
    for k in range(FOLDS):
        out = [l for l, t in zip(ls, of) if lots[t] == k]
        if not out:
            continue
        known = [l for l, t in zip(ls, of) if lots[t] != k]
        st, past = teach(known, cfg), remembered(known)
        before += sum(right_(l, None, ids) for l in out)
        after += sum(right_({**l, "signs": {**l["signs"], "similar": l["signs"].get("similar", []) + recall(l["flags"].get("words") or [], past)}}, st, ids) for l in out)
    return {"n": len(ls), "before": before, "after": after}


NOTHING = {"signs": {}, "trust": {}, "trust_harm": {}, "flags": {}, "votes": {}, "used": False, "why": "No decision has been learned from yet.", "check": None, "n": 0}


def rebuild():
    cfg, ls = settings(), lessons()[-400:]
    if not ls:
        st = dict(NOTHING)
    else:
        st = teach(ls, cfg)
        ck = check(ls[-150:], cfg) if len(ls) >= ENOUGH else None
        worse = bool(ck) and ck["after"] < ck["before"]
        st.update(n=len(ls), check=ck, used=cfg["on"] and not worse, why="Learning is switched off." if not cfg["on"] else "Not used: on earlier decisions it did worse than the usual values (%d of %d right instead of %d)." % (ck["after"], ck["n"], ck["before"]) if worse
                  else "In use. Tested on earlier decisions it had not seen: %d of %d right, %d with the usual values." % (ck["after"], ck["n"], ck["before"]) if ck else "In use. It is tested against the usual values from %d decisions on." % ENOUGH)
    store.set_setting("learned", st)
    return st


def state():
    return store.get_setting("learned", NOTHING)


def active():
    s = state()
    return s if s.get("used") else None


def switch(lesson_id, on):
    l = store.one("SELECT * FROM lessons WHERE id=?", lesson_id)
    if not l:
        raise KeyError("Not found")
    if l["state"] == "replaced":
        raise ValueError("A later decision replaced this one.")
    store.run("UPDATE lessons SET state=? WHERE id=?", "on" if on else "off", lesson_id)
    store.system_log("lesson_on" if on else "lesson_off", {"lesson": lesson_id, "url": l["url"]})
    return rebuild()


def public():
    st, k = state(), knowledge.get()
    label = {t["id"]: t["label"] for t in k["website_types"]}
    flag = {f["id"]: f["label"] for f in k["flags"]}
    where = lambda key: {"story": "Complaint", "told": "Complaint", "word": "Website content", "words": "Keywords", "url": "Address", "name": "Address", "copies": "Address", "shows": "Keywords", "asks": "Form", "brand+secret": "Form", "pays": "Payment", "payment": "Payment", "flag": "Red flag", "like": "Similar website", "memory": "Similar website", "joined": "Infrastructure", "age": "Domain age", "phish": "Structure", "names": "Blacklist", "decided": "Earlier decision"}.get(key.split(":")[0], "Other")
    signs = []
    for key, d in st["signs"].items():
        for ty, x in [("harmful", d["h"])] + list(d["t"].items()):
            if abs(x) >= .05:
                signs.append({"sign": d.get("say", key), "where": where(key), "for": label.get(ty, "Harmful"), "change": round(x, 2), "seen": d["n"]})
    signs.sort(key=lambda s: -abs(s["change"]))
    return {"settings": settings(), "names": {a: b[0] for a, b in NAMES.items()}, "used": st["used"], "why": st["why"], "check": st["check"], "signs": signs[:80],
            "inputs": [{"name": engine.INPUTS[i][0], "trust": round(100 * st["trust"].get(i, 1)), "trust_harm": round(100 * st.get("trust_harm", {}).get(i, 1)), "right": st["votes"].get(i, [0, 0])[0], "wrong": st["votes"].get(i, [0, 0])[1]} for i in engine.INPUTS],
            "flags": sorted(({"name": flag.get(i, i), "factor": round(100 * x)} for i, x in st["flags"].items() if abs(x - 1) >= .02), key=lambda x: x["factor"]),
            "lessons": [{**{a: l[a] for a in ("id", "site_id", "time", "who", "url", "state", "decision")}, "said": label.get(l["said"], l["said"]), "right": "Benign/legitimate website" if not l["harmful"] else label.get(l["right"], l["right"]) if l["right"] else "Not this type",
                         "agreed": l["said"] == (l["right"] if l["harmful"] else "benign"), "case_id": (store.one("SELECT case_id FROM sites WHERE id=?", l["site_id"]) or {}).get("case_id")} for l in store.rows("SELECT * FROM lessons ORDER BY id DESC LIMIT 200")]}
