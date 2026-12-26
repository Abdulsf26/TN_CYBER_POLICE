"""Which address does a scam family take next?

A blocked betting or loan website usually comes back under a nearly identical name: another number, another ending, "vip" added.
A name is taken apart into  front word + own word + number + back word + ending.  How often each change happens was counted on a
public list of real websites (defaults/names.json). The cost of a change is -log2 of its share, so the cheapest names are the
likeliest ones. The best names are drawn with a heap, in order of cost, without ever building the whole list of combinations.
"""
import heapq
import json
import math
import re
from collections import Counter

from . import config, rules

DATA = json.loads((config.ROOT / "app" / "defaults" / "names.json").read_text(encoding="utf-8")) if (config.ROOT / "app" / "defaults" / "names.json").exists() else {}
FRONT = "my the go get new play top best win e i m vip app www pro real try join official online super big".split()
BACK = ("vip app win pay live online official login club bet games game play india in ind pro plus site web help support care desk cash money shop store sale deal deals offer offers loan loans trade trading "
        "invest fx coin crypto casino slot slots sport sports exchange exch id book link links top new now one zone hub world group global service services secure verify update kyc net io co tv asia king gold star max x").split()
_front, _back = sorted(FRONT, key=len, reverse=True), sorted(BACK, key=len, reverse=True)
MOST = 14  # choices kept for each part


def split(domain):
    """(front, own word, number, back, ending, form) of one name. The form keeps the order and the dashes, so nothing is lost."""
    reg = rules.registrable(domain)
    lab, _, end = reg.partition(".")
    if lab.startswith("xn--") or not re.search(r"[a-z]", lab):
        return "", lab, "", "", end, "w"
    form, core, front, num, back = "w", lab, "", "", ""
    # from the end: a number, a known word, or a word and then a number
    m = re.fullmatch(r"(.*[a-z].*?)(-?)(\d{1,4})", core)
    if m:
        core, num, form = m[1], m[3], "w" + m[2] + "n"
    for w in _back:
        if core.endswith("-" + w) or core.endswith(w) and len(core) - len(w) >= 4:
            core = core[:-len(w)]
            back, form = w, form.replace("w", "w-b" if core.endswith("-") else "wb")
            core = core.rstrip("-")
            break
    if back and not num:
        m = re.fullmatch(r"(.*[a-z].*?)(-?)(\d{1,4})", core)
        if m:
            core, num, form = m[1], m[3], form.replace("w", "w" + m[2] + "n", 1)
    for w in _front:
        if core.startswith(w + "-") and len(core) > len(w) + 3 or len(w) > 1 and core.startswith(w) and len(core) - len(w) >= 4:
            core, front = core[len(w):], w
            form = ("f-" if core.startswith("-") else "f") + form
            core = core.lstrip("-")
            break
    return front, core, num, back, end, form


def own(domain):
    """The word all names of a family have in common."""
    return split(domain)[1]


def _cost(share):
    return -math.log2(max(share, 1e-7))


def _best(shares):
    """{value: share} as a list of (cost, value), cheapest first."""
    return sorted(((_cost(p), v) for v, p in shares.items()), key=lambda x: (x[0], len(x[1]), x[1]))[:MOST]


def _mixed(seen, usual, k):
    """What this family did itself counts first, the general experience fills up. k: how many own observations it is worth."""
    n = sum(seen.values())
    return {v: (seen.get(v, 0) + k * usual.get(v, 0)) / (n + k) for v in {*seen, *usual}}


def _steps(num, usual):
    """Other numbers of the same length: the steps up and down are counted as well, so 365 leads to 366."""
    out = dict(usual)
    if num:
        for step, w in DATA.get("step", {"1": .3, "2": .1, "-1": .1}).items():
            n = int(num) + int(step)
            if n > 0:
                v = str(n).zfill(len(num)) if num[0] == "0" else str(n)
                out[v] = out.get(v, 0) + w
    return out


def cheapest(lists):
    """Combinations of one value from each list, cheapest first. Each list is sorted; only the border of what was taken is kept."""
    first = (0,) * len(lists)
    heap, met = [(sum(l[0][0] for l in lists), first)], {first}
    while heap:
        c, at = heapq.heappop(heap)
        yield c, [l[i][1] for l, i in zip(lists, at)]
        for k, i in enumerate(at):
            nxt = at[:k] + (i + 1,) + at[k + 1:]
            if i + 1 < len(lists[k]) and nxt not in met:
                met.add(nxt)
                heapq.heappush(heap, (c + lists[k][i + 1][0] - lists[k][i][0], nxt))


KINDS = {"end": "Other ending", "number": "Other number", "back": "Other word at the end", "front": "Other word in front", "dash": "With or without a dash",
         "number+end": "Other number and ending", "back+end": "Other word and ending", "front+end": "Other front word and ending", "dash+end": "Dash and ending"}
PLACE = {"front": 0, "number": 2, "back": 3, "end": 4, "dash": 5}


def _write(p):
    part = {"f": p[0], "w": p[1], "n": p[2], "b": p[3], "-": "-"}
    return "".join(part[c] for c in p[5]) + "." + p[4]


def _turn(p, i, v):
    """The same name with one part changed."""
    q, form = list(p), p[5]
    if i == 5:
        q[5] = form.replace("-", "") if "-" in form else re.sub(r"(?<=[fwn])(?=[wb])", "-", form)
        return q
    k = "fwnb"[i]
    q[i] = v
    if not v:
        form = form.replace(k, "")
    elif k not in form:
        d = "-" if "-" in form else ""
        form = "f" + d + form if k == "f" else form + d + "b" if k == "b" else form.replace("w", "wn", 1)
    q[5] = re.sub(r"-+", "-", form).strip("-")
    return q


def _stream(kind, p, start, tables, seen_end):
    """All names reached from one label by one kind of change, cheapest first."""
    i, two = PLACE[kind.split("+")[0]], "+" in kind
    lists = []
    if kind != "end":
        now = p[i]
        if i == 5:
            lists.append([(0.0, "")] if p[0] or p[3] else [])
        else:
            t = _steps(now, tables["number"]) if i == 2 else tables[kind.split("+")[0]]
            t = {v: x for v, x in t.items() if v != now}
            lists.append(_best(t))
    if kind == "end" or two:
        lists.append([x for x in tables["end2" if two else "end"] if x[1] not in seen_end])
    if all(lists):
        for c, vals in cheapest(lists):
            q = list(p) if kind == "end" else _turn(p, i, vals[0])
            if "end" in kind:
                q[4] = vals[-1]
            yield start + c, _write(q), kind, p


def predict(domains, most=40, ends=None):
    """The likeliest next names of a family, best first: [{domain, chance, how, like}]. chance: share of 100, before looking anything up."""
    domains = list(dict.fromkeys(rules.registrable(d) for d in domains))
    parts = [p for p in map(split, domains) if len(p[1]) >= 3 and p[4]]
    if not parts:
        return []
    have, n = set(domains), len(parts)
    c = [Counter(p[i] for p in parts) for i in range(5)]
    usual = dict(DATA.get("end") or {"com": .4, "net": .1, "org": .06, "in": .06})
    for e, w in (ends or {}).items():  # endings seen on the bad websites of this office
        usual[e] = usual.get(e, 0) * .7 + .3 * w
    tables = {k: _mixed(Counter({v: x for v, x in c[i].items()}), DATA.get(k) or {"": 1}, 3) for k, i in PLACE.items() if i < 4}
    for k, t in (("end", usual), ("end2", DATA.get("end2") or usual)):
        tables[k] = sorted(((_cost(x), v) for v, x in _mixed(c[4], t, 6).items()), key=lambda x: (x[0], x[1]))[:60]
    share = DATA.get("kind") or {k: 1 / len(KINDS) for k in KINDS}
    labels, streams = {}, []
    for p in parts:
        labels.setdefault(_write(p).split(".")[0], []).append(p)
    for l in labels.values():
        w, seen_end = len(l) / n, {p[4] for p in l}
        for k, x in share.items():
            if "end" in k:
                streams.append(_stream(k, l[0], _cost(w * x), tables, seen_end))
            else:
                streams += [_stream(k, p, _cost(x / n), tables, seen_end) for p in l[:6]]
    got = {}
    for i, (cost, name, kind, p) in enumerate(heapq.merge(*streams)):
        if i >= most * 10:
            break
        if name in have or len(name) > 63:
            continue
        o = got.setdefault(name, {"domain": name, "p": 0.0, "how": KINDS[kind], "like": _write(p)})
        o["p"] += 2 ** -cost  # several ways to the same name add up
    out = sorted((o for o in got.values() if rules.looks_like_domain(o["domain"])), key=lambda o: (-o["p"], o["domain"]))[:most]
    for o in out:
        o["chance"] = round(100 * o.pop("p"), 1)
    return out


def learn(domains):
    """Count over real families: hide one name after the other and see by which change it is reached from the rest."""
    fam = {}
    for d in domains:
        p = split(d)
        if len(p[1]) >= 5:
            fam.setdefault(p[1], []).append(p)
    c, n = {k: Counter() for k in ("front", "number", "back", "end", "end2", "step", "kind")}, 0
    for l in fam.values():
        if not 2 <= len(l) <= 60:
            continue
        n += 1
        for p in l:
            best = None
            for q in l:
                diff = [k for k, i in PLACE.items() if (p[i] != q[i] if i < 5 else p[5] != q[5] and p[0] == q[0] and p[2] == q[2] and p[3] == q[3])]
                if diff and (best is None or len(diff) < len(best[0])):
                    best = (diff, q)
            if not best:
                continue
            diff, q = best
            kind = "+".join(k for k in ("number", "back", "front", "dash", "end") if k in diff)
            w = 1 / len(l)
            if kind in KINDS:
                c["kind"][kind] += w
            for k in diff:
                if k != "dash":
                    c["end2" if k == "end" and len(diff) > 1 else k][p[PLACE[k]]] += w
            if "number" in diff and p[2] and q[2] and abs(int(p[2]) - int(q[2])) <= 9:
                c["step"][str(int(p[2]) - int(q[2]))] += w
    out = {"families": n}
    for k, cc in c.items():
        whole = sum(cc.values()) or 1
        if k == "step":
            whole = c["number"].total() or 1
        out[k] = {v: round(x / whole, 5) for v, x in cc.most_common(80)}
    return out
