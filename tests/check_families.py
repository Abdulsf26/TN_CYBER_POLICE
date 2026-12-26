"""Quick check of families, next names and the letter plan, without browser or network (a few seconds).

    python tests/check_families.py
    python tests/check_families.py LIST.txt     measures the prediction on a list of real domains, one per line
"""
import json
import os
import random
import shutil
import sys
import tempfile
import time
import zlib
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["PATROL_DATA"] = tmp = tempfile.mkdtemp()
from app import families, names, rules, store  # noqa: E402

BAD = []


def ok(what, good, seen=""):
    print("PASS " if good else "FAIL ", what, "" if good else "  <- %s" % (seen,))
    if not good:
        BAD.append(what)


def site(name, text=(), **keys):
    return {"name": name, "keys": {k: keys.get(k, []) for k in families.KINDS}, "text": list(text), "frame": [], "msig": families._signature(list(text)), "fsig": []}


def small():
    for d in ("lucky-bet777.com", "lotus365.vip", "my-lotus-365-bet.co.in", "best-win22casino.top", "1xbet.com"):
        ok("The parts of %s give the same name again" % d, names._write(names.split(d)) == d, names.split(d))
    got = names.predict(["lotus365.com", "lotus365.in", "lotus366.vip"])
    ok("The next number of a series is among the names", any("367" in x["domain"] for x in got), got[:9])
    ok("No known name is offered again, none twice", len({x["domain"] for x in got} | {"lotus365.com", "lotus365.in", "lotus366.vip"}) == len(got) + 3)
    ok("Names come likeliest first", [x["chance"] for x in got] == sorted((x["chance"] for x in got), reverse=True))
    a, b = [[(0, "a"), (1, "b"), (5, "c")], [(0, "x"), (2, "y")]], []
    for c, v in names.cheapest(a):
        b.append(c)
    ok("Combinations come in order of cost, each once", b == sorted(b) and len(b) == 6, b)

    R = random.Random(1)
    base = [R.randrange(1 << 32) for _ in range(200)]
    near = sorted(base[:180] + [R.randrange(1 << 32) for _ in range(20)])
    S = [site("one.com", pay=["upi:x@ybl"]), site("two.com", pay=["upi:x@ybl"]), site("three.com", base), site("four.com", near), site("five.com", ip=["1.1.1.1"]), site("six.com", ip=["1.1.1.1"])]
    g, held = families.join(len(S), families.pairs(S))
    groups = sorted(sorted(S[i]["name"] for i in v) for v in g.values())
    ok("Same UPI ID joins, same wording joins", ["one.com", "two.com"] in groups and ["four.com", "three.com"] in groups, groups)
    ok("A shared server alone does not join", ["five.com"] in groups and ["six.com"] in groups, groups)
    worst = 1
    for _ in range(400):
        T = {k: set(R.sample(range(14), R.randint(1, 6))) for k in range(9)}
        W = {s: R.randint(1, 9) for s in range(14)}
        best = max(sum(W[s] for s in set().union(*(T[k] for k in c))) for c in combinations(T, 3))
        worst = min(worst, sum(x[2] for x in families.letters(T, W, 3)) / best)
    ok("The letter plan is never below 63% of the best plan (400 small cases, all plans tried)", worst >= .632, worst)
    S = []
    for f in range(1000):
        base = [R.randrange(1 << 32) for _ in range(200)]
        S += [site("n%dx%d.com" % (f, m), sorted(base[:185] + [R.randrange(1 << 32) for _ in range(15)])) for m in range(5)]
    t = time.time()
    g, _ = families.join(len(S), families.pairs(S))
    t = time.time() - t
    ok("5,000 websites of 1,000 families: %d families in %.1f s" % (len(g), t), len(g) == 1000 and t < 30, len(g))


def measure(path):
    """Families are parted by a checksum of their own word: one half teaches, the other half is asked."""
    D = sorted({rules.registrable(x.strip()) for x in open(path, encoding="utf-8") if x.strip() and x[0] != "#" and rules.looks_like_domain(rules.registrable(x.strip()))})
    half = lambda w: zlib.crc32(w.encode()) % 2
    P = {d: names.own(d) for d in D}
    names.DATA = names.learn(d for d in D if half(P[d]) == 0)
    fam = {}
    for d in D:
        if half(P[d]) and len(P[d]) >= 5:
            fam.setdefault(P[d], []).append(d)
    F = [sorted(v) for v in fam.values() if 4 <= len(v) <= 40]
    random.seed(4)
    random.shuffle(F)
    F, hit = F[:3000], {5: 0, 20: 0, 40: 0}
    for i, f in enumerate(F):
        random.Random(i).shuffle(f)
        k = max(1, len(f) // 4)
        got = [x["domain"] for x in names.predict(f[k:])]
        for n in hit:
            hit[n] += bool(set(f[:k]) & set(got[:n]))
    print("%d names, taught by %d families, asked about %d others" % (len(D), names.DATA["families"], len(F)))
    print("A hidden name of the family is among the first " + ", ".join("%d: %.1f%%" % (n, 100 * h / len(F)) for n, h in hit.items()))


store.init()
families.init()
measure(sys.argv[1]) if len(sys.argv) > 1 else small()
shutil.rmtree(tmp, ignore_errors=True)
print("ALL PASSED" if not BAD else "%d FAILED" % len(BAD))
sys.exit(bool(BAD))
