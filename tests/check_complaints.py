"""One number, one complaint: by file, by hand, from a backup, at the same moment, and in older data. Run: python tests/check_complaints.py"""
import io
import os
import sqlite3
import sys
import tempfile
import threading
import uuid
from pathlib import Path

os.environ["PATROL_DATA"] = tempfile.mkdtemp(prefix="patrol_c_")
sys.path.insert(0, str(Path(__file__).parent.parent))
from app import config, intake, pipeline, profile, store  # noqa: E402

store.init()
intake.prepare()
S, bad, done = Path(__file__).parent.parent / "demo" / "samples" / "ncrp_daily_2026-12-22.xlsx", 0, 0


def ok(name, right, seen=""):
    global bad, done
    done, bad = done + 1, bad + (not right)
    print(("PASS " if right else "FAIL ") + name, "" if right else seen)


def stage(data):
    p = config.STAGING / uuid.uuid4().hex
    p.write_bytes(data)
    return p


def put(data, name="x.csv", title="", layout="ncrp"):
    cid = store.create_case(title or "Case", "t", "p")
    sid = pipeline.import_file(cid, name, stage(data), "data", layout, "rules", wait=True)
    return cid, store.one("SELECT * FROM sources WHERE id=?", sid)


def refused(fn):
    try:
        fn()
    except ValueError as e:
        return str(e)
    return ""


count = lambda: store.one("SELECT COUNT(*) AS n FROM complaints")["n"]
r = intake.check(S.name, stage(S.read_bytes()))
total = r["total"]
ok("A new file is all new", r["new"] == total and total > 5, r)
put(S.read_bytes(), S.name)
ok("Every complaint is kept", count() == total, count())
r = intake.check(S.name, stage(S.read_bytes()))
ok("The same file again: nothing new", r["known"] == total and not r["new"], {k: v for k, v in r.items() if k != "rows"})
cid, src = put(S.read_bytes(), S.name)
ok("Importing it anyway adds nothing", count() == total, count())
ok("The officer is told", "ALREADY_THERE" in src["validation"], src["validation"])
ok("No identifier is counted twice", not store.one("SELECT COUNT(*) AS n FROM entities WHERE case_id=? AND type='url'", cid)["n"])
one = store.one("SELECT * FROM complaints ORDER BY id LIMIT 1")
ok("No website is made from repeats", profile.collect(cid) == 0)
before = count()
r = intake.daily(S.name, stage(S.read_bytes()), "", "t")
ok("Automate with a known file makes no case", r["new"] == 0 and r["case"] == one["case_id"], r)

spaced = " ".join(one["ref"][i:i + 4] for i in range(0, len(one["ref"]), 4))
ok("Spaces in a number do not help", "already" in refused(lambda: intake.typed({"number": spaced, "date": "24-12-2026", "text": "Another text here"}, "t")))
ok("Digits of another script do not help", intake.key("１２3") == "123" and intake.key("33012260000825.0") == "33012260000825")
ok("Tamil numbers of complaints stay different", intake.key("கா-1") != intake.key("கி-1"))
r = intake.typed({"number": "TN/77/2026", "date": "24-12-2026", "text": "Paid 500 to www.fake-shop-one.com by UPI abc@ybl"}, "t")
ok("A typed complaint is kept", store.one("SELECT ref FROM complaints WHERE id=?", r["id"])["ref"] == "TN/77/2026")
profile.collect(r["case"])
ok("Its website is found", [s["host"] for s in profile.sites(r["case"], r["id"])] == ["www.fake-shop-one.com"], profile.sites(r["case"]))
ok("The same number typed again is refused", "already" in refused(lambda: intake.typed({"number": "tn-77-2026", "text": "Some other words"}, "t")))
a = intake.typed({"text": "Call from a stranger asking for the OTP"}, "t")
ok("Without a number the app gives one", a["ref"].startswith("CP-") and a["case"] == r["case"], a)
ok("A wrong date is refused", "date" in refused(lambda: intake.typed({"date": "99-99-2026", "text": "long enough"}, "t")).lower())

n = count()
csv = "Number,Date,Category,What was reported\nZ1,20-12-2026,Fraud,first text about a shop\nZ1,20-12-2026,Fraud,second text\nz 1,20-12-2026,Fraud,first text about a shop\n%s,20-12-2026,Fraud,changed text\n,21-12-2026,Fraud,a story without number\n,21-12-2026,Fraud,a story without number\n" % one["ref"]
r = intake.check("t.csv", stage(csv.encode()))
ok("States of a mixed file", (r["new"], r["twice"], r["changed"]) == (2, 3, 1), {k: v for k, v in r.items() if k != "rows"})
put(csv.encode())
ok("Only the new ones are kept", count() == n + 2, count() - n)
put(csv.encode())
ok("Rows without a number are not doubled either", count() == n + 2, count() - n)
ok("The first text of a number stays", store.one("SELECT narrative FROM complaints WHERE id=?", one["id"])["narrative"] == one["narrative"])

intake.typed({"number": "F-1", "date": "2026-12-01", "text": "=1+1 looks like a formula"}, "t")
n, all_refs = count(), {x["ref"] for x in store.rows("SELECT ref FROM complaints")}
for kind in ("csv", "xlsx"):
    b = intake.backup(kind)
    r = intake.check("b." + kind, stage(b))
    ok("The backup as %s holds everything" % kind, r["total"] == n and r["known"] == n, {k: v for k, v in r.items() if k != "rows"} | {"odd": [x for x in r["rows"] if x["state"] != "known"][:2]})
xb = intake.backup("xlsx")
from openpyxl import load_workbook  # noqa: E402
ws = load_workbook(io.BytesIO(xb)).active
ok("The backup has the columns of the page", [c.value for c in ws[1]][:4] == ["Number", "Date", "Category", "What was reported"])
ok("No cell of the backup is a formula", all(c.data_type != "f" for row in ws for c in row))
keep = {x["refkey"]: (x["date"], x["category"], x["narrative"]) for x in store.rows("SELECT * FROM complaints")}
with store.db() as c:
    c.execute("DELETE FROM complaints")
put(xb, "backup.xlsx")
back = {x["refkey"]: (x["date"], x["category"], x["narrative"]) for x in store.rows("SELECT * FROM complaints")}
ok("An empty app gets everything back from the backup", back == keep, [(keep[k], back.get(k)) for k in keep if keep[k] != back.get(k)][:2])
ok("The empty template is refused with a reason", bool(refused(lambda: intake.check("t.xlsx", stage(intake.template("xlsx"))))))

n = count()
same = "Number,Date,Category,What was reported\n" + "".join("P%d,20-12-2026,Fraud,story %d\n" % (i, i) for i in range(60))
ts = [threading.Thread(target=put, args=(same.encode(),)) for _ in range(4)]
[t.start() for t in ts], [t.join() for t in ts]
ok("Four imports at the same moment", count() == n + 60, count() - n)
errs = []


def race():
    try:
        intake.typed({"number": "RACE-1", "text": "typed at the same time"}, "t")
    except ValueError as e:
        errs.append(str(e))


ts = [threading.Thread(target=race) for _ in range(4)]
[t.start() for t in ts], [t.join() for t in ts]
ok("Four officers type the same number", store.one("SELECT COUNT(*) AS n FROM complaints WHERE refkey='RACE1'")["n"] == 1 and len(errs) == 3, errs)
try:
    store.run("INSERT INTO complaints(case_id,ref,refkey) VALUES('x','RACE-1','RACE1')")
    ok("The database itself refuses a repeat", False)
except sqlite3.IntegrityError:
    ok("The database itself refuses a repeat", True)

with store.db() as c:  # data of an older version
    c.execute("DROP INDEX ux_ref")
    c.execute("UPDATE complaints SET refkey=''")
    c.execute("INSERT INTO complaints(case_id,source_id,tbl,row,ref,refkey,narrative) SELECT case_id,source_id,tbl,row,ref,'',narrative FROM complaints WHERE ref='P1'")
n = count()
ok("Older data is cleaned once", intake.prepare() == 1 and count() == n - 1 and intake.prepare() == 0)
print("%d of %d" % (done - bad, done))
sys.exit(bool(bad))
