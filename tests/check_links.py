"""Quick check of the linking engine, without browser or network (a few seconds).

    python tests/check_links.py
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["PATROL_DATA"] = tmp = tempfile.mkdtemp()
from app import graph, store  # noqa: E402

BAD = []


def ok(what, good, seen=""):
    print("PASS " if good else "FAIL ", what, "" if good else "  <- %s" % (seen,))
    if not good:
        BAD.append(what)


def source(i, name="a.xlsx", kind="file"):
    store.run("INSERT INTO sources(id,case_id,name,kind,created) VALUES(?,?,?,?,?)", i, "C%d" % i, name, kind, store.now())


def add(src, row, ref, found, story="", role="suspect", complaint=True):
    if complaint:
        store.run("INSERT INTO complaints(case_id,source_id,tbl,row,ref,narrative,fields) VALUES(?,?,?,?,?,?,'{}')", "C%d" % src, src, "S", row, ref, story)
    for t, v in found:
        store.run("INSERT INTO entities(case_id,source_id,tbl,row,col,type,value,confidence,role) VALUES(?,?,?,?,?,?,?,?,?)", "C%d" % src, src, "S", row, "x", t, v, .95, role)


def node(key):
    return store.one("SELECT * FROM gnodes WHERE key=?", key)


def match(ref):
    return store.one("SELECT m.* FROM gmatch m JOIN gnodes n ON n.id=m.node WHERE n.label=?", ref)


store.init()
with store.db() as c:
    c.execute("PRAGMA foreign_keys=OFF")
graph.init()
A, B, C, D, E = ("3301226000%04d" % i for i in range(1, 6))
story = "They called me and said that my parcel was held at the airport and that I must pay a customs fee at once or the police would come to my house and arrest me"
source(1)
add(1, 1, A, [("phone", "+919000011111"), ("domain", "bad-one.xyz")], story)
add(1, 2, B, [("upi", "crook@ybl"), ("domain", "google.com"), ("phone", "1800112211")])
graph.sync()
ok("Every complaint and identifier becomes a node", all(node(k) for k in ("complaint:" + A, "complaint:" + B, "phone:+919000011111", "upi:crook@ybl", "domain:bad-one.xyz")))
ok("Complaints that share nothing are not linked", not match(A) and not match(B) and node("complaint:" + A)["grp"] != node("complaint:" + B)["grp"])
source(2)
add(2, 1, C, [("phone", "+919000011111"), ("domain", "google.com")])
graph.sync()
ok("A new complaint with a known number is linked with the old one", match(C) and match(C)["count"] == 1 and match(C)["seen"] == "", match(C))
ok("The older complaint is not reported as new", not match(A), match(A))
ok("A website everyone uses does not link", node("complaint:" + B)["grp"] != node("complaint:" + C)["grp"])
add(2, 2, D, [("upi", "crook@ybl"), ("domain", "bad-one.xyz")])
graph.sync()
ok("One new complaint joins two groups", len({node("complaint:" + x)["grp"] for x in (A, B, C, D)}) == 1 and match(D)["count"] == 2, match(D))
w = graph.way(node("complaint:" + B)["id"], node("complaint:" + C)["id"])
ok("The way between two complaints is found", w["found"] and len(w["nodes"]) == 7, [n["label"] for n in w["nodes"]])
n = store.one("SELECT COUNT(*) AS n FROM gedges")["n"]
store.set_setting("graph", {"ent": 0, "comp": 0})
graph.sync()
ok("Reading the same data again changes nothing", store.one("SELECT COUNT(*) AS n FROM gedges")["n"] == n)
source(3)
add(3, 1, E, [("phone", "+919000011111")], role="complainant")
graph.sync()
ok("The complainant's own number is no link", not match(E), match(E))
add(3, 2, "33012260000006", [], story.replace("airport", "station"))
graph.sync()
m = match("33012260000006")
ok("The same story is a lead, but does not join groups", m and "story" in m["via"] and node("complaint:33012260000006")["grp"] != node("complaint:" + A)["grp"], m)
u = node("upi:crook@ybl")["id"]
graph.aside(u, True)
ok("A point set aside splits the group", node("complaint:" + B)["grp"] != node("complaint:" + D)["grp"])
graph.aside(u, False)
ok("Putting it back joins the group again", node("complaint:" + B)["grp"] == node("complaint:" + D)["grp"])
for t in ("entities", "complaints"):
    store.run("DELETE FROM %s WHERE source_id=3" % t)
graph.forget(3)
add(3, 1, "33012260000007", [("domain", "bad-one.xyz")])
graph.sync()
ok("An import that starts again is read again", match("33012260000007") and match("33012260000007")["count"] == 2, match("33012260000007"))
source(4, "calls.xlsx")
add(4, 9, "", [("phone", "+919000011111")], complaint=False)
graph.sync()
ok("A row of any spreadsheet becomes a node too", node("record:4/S/9") and node("record:4/S/9")["grp"] == node("complaint:" + A)["grp"])
before = {node("complaint:" + x)["grp"] == node("complaint:" + A)["grp"] for x in (B, C, D)}
graph.rebuild()
ok("Building everything new gives the same groups", before == {node("complaint:" + x)["grp"] == node("complaint:" + A)["grp"] for x in (B, C, D)} == {True})

def records(link, rows, synced):
    """A linked database as app/linkdb.py leaves it: rows of (number, category, identifiers)."""
    with store.db() as c:
        c.execute("DELETE FROM db_records WHERE link_id=?", (link,))
        c.execute("DELETE FROM db_index WHERE link_id=?", (link,))
        for n, (num, cat, found) in enumerate(rows, 1):
            r = c.execute("INSERT INTO db_records(link_id,row,shown) VALUES(?,?,?)", (link, n, json.dumps({"no": num, "category": cat}))).lastrowid
            c.executemany("INSERT INTO db_index VALUES(?,?,?,?)", [(link, t, v, r) for t, v in found])
        c.execute("INSERT INTO db_links(id,name,tbl,cols,enabled,state,records,synced) VALUES(?,?,?,?,1,'ok',?,?) ON CONFLICT(id) DO UPDATE SET synced=excluded.synced, enabled=1", (link, "Old records %d" % link, "t", json.dumps({"no": "ref", "category": "show"}), len(rows), synced))


OLD = [("R-1", "Loan", [("phone", "+919811122233"), ("upi", "old.loan@ybl")]), ("R-2", "Job", [("phone", "+919811199999")]), (A, "Parcel", [("upi", "parcel.old@ybl")])]
source(9)
F, G = "33012260000091", "33012260000092"
add(9, 1, F, [("phone", "+919811122233")])
graph.sync()
records(1, OLD, "a")
graph.sync()
ok("Every record of a linked database becomes a node", graph.status()["databases"] == 3, graph.status())
ok("A complaint meets the record that names the same number", match(F) and match(F)["count"] == 1, match(F))
ok("The same complaint number joins complaint and record", any(e["kind"] == "Same complaint number" for e in graph.details(node("complaint:" + A)["id"])["links"]))
records(2, [("X-7", "Loan", [("upi", "old.loan@ybl")])], "a")
graph.sync()
near = graph.direct(node("complaint:" + F)["id"])
ok("Two linked databases meet in one network", node("complaint:" + F)["grp"] == store.one("SELECT grp FROM gnodes WHERE label LIKE 'X-7%'")["grp"] and near[0]["kind"] == "record", near)
add(9, 2, G, [("upi", "old.loan@ybl")])
graph.sync()
ok("A new complaint finds both old records at once", match(G) and match(G)["count"] == 2, match(G))
ids = {r["key"]: r["id"] for r in store.rows("SELECT id, key FROM gnodes WHERE key LIKE 'db:1:%'")}
records(1, [OLD[2], OLD[0]], "b")
graph.sync()
now = {r["key"]: r["id"] for r in store.rows("SELECT id, key FROM gnodes WHERE key LIKE 'db:1:%'")}
ok("Read again in another order: records stay, a deleted one goes", len(now) == 2 and all(ids[k] == v for k, v in now.items()), (ids, now))
ok("What the record shows still belongs to it", graph.details(store.one("SELECT id FROM gnodes WHERE label LIKE 'R-1%'")["id"])["record"].get("category") == "Loan")
store.run("UPDATE db_links SET enabled=0 WHERE id=1")
graph.sync()
ok("A database that is switched off leaves the network", graph.status()["databases"] == 1 and match(F) is None and node("complaint:" + F)["grp"] != node("complaint:" + G)["grp"], (graph.status(), match(F)))

shutil.rmtree(tmp, ignore_errors=True)
print("\n%s" % ("ALL PASSED" if not BAD else "FAILED: " + "; ".join(BAD)))
sys.exit(bool(BAD))
