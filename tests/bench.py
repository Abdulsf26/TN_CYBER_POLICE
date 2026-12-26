"""Times of the main algorithms on a large invented complaint file. Run: python tests/bench.py [complaints]"""
import cProfile
import os
import pstats
import random
import sys
import tempfile
import time
import uuid
from pathlib import Path

os.environ["PATROL_DATA"] = tempfile.mkdtemp(prefix="patrol_b_")
sys.path.insert(0, str(Path(__file__).parent.parent))
from app import config, graph, intake, intel, linkdb, refs, store  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 3000
random.seed(4)
store.init()
intake.prepare()
for m in (intel, linkdb, refs):
    m.start()
graph.init()  # without its background worker, which would do the same work at the same time
gangs = [("98%08d" % random.randrange(10 ** 8), "pay%d@okaxis" % i, "http://scam-%d-bonus.test/pay" % i) for i in range(N // 20)]
rows = ["Number,Date,Category,What was reported"]
for i in range(N):
    p, u, w = random.choice(gangs)
    rows.append('B%06d,%02d-11-2026,Online fraud,"I saw an offer on %s and was called from %s. I paid Rs %d to %s. My own number is 97%08d."' % (i, i % 28 + 1, w, p, 1000 + i, u, i))


def timed(name, fn):
    pr = cProfile.Profile()
    t = time.perf_counter()
    if "-p" in sys.argv:
        pr.enable()
    r = fn()
    pr.disable()
    print("%-34s %8.2f s" % (name, time.perf_counter() - t), flush=True)
    if "-p" in sys.argv:
        pstats.Stats(pr).sort_stats("cumulative").print_stats(16)
    return r


def load():
    p = config.STAGING / uuid.uuid4().hex
    p.write_text("\n".join(rows))
    intake.daily("b.csv", p, "", "t")
    end = time.time() + 900
    while store.one("SELECT 1 AS x FROM sources WHERE status='processing'") and time.time() < end:
        time.sleep(.05)


print("%d complaints" % N)
timed("Read the file", load)
print({t: store.one("SELECT COUNT(*) AS n FROM " + t)["n"] for t in ("complaints", "entities", "sites")})
try:
    load()
except ValueError as e:
    print("Same file again:", e)
timed("Connect everything", graph.rebuild)
timed("Connect, nothing new", graph.sync)
timed("List of groups", graph.groups)
timed("Picture of the largest group", lambda: graph.picture(grp=(graph.groups(1) or [{}])[0].get("grp")))
rng = [str(random.randrange(10 ** 9)) + ".test" for _ in range(200)]
timed("200 names against look-alikes", lambda: (intel.lookalikes("x.test"), [intel.lookalikes(d) for d in rng]))
import shutil  # noqa: E402
shutil.rmtree(os.environ["PATROL_DATA"], ignore_errors=True)
os._exit(0)
