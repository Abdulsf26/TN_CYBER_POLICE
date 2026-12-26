"""Complaints on their way in: one number is one complaint, whatever way it comes. Also the backup in the columns of the Complaints page."""
import csv
import io
import json
import re
import shutil
import unicodedata
import uuid
from datetime import datetime

from . import config, jobs, pipeline, store, validate

COLUMNS = ["Number", "Date", "Category", "What was reported", "Websites"]
CATEGORY = ("category", "sub_category", "crime_category", "crime_sub_category", "subcategory")


def key(ref):
    """'3301 2260-000825', '33012260000825.0' and '33012260000825' are the same number."""
    s = re.sub(r"\.0+$", "", unicodedata.normalize("NFKC", str(ref or "")).strip())
    return "".join(c for c in s.upper() if c.isalnum() or unicodedata.category(c)[0] == "M")


def same(text):
    return re.sub(r"\W+", " ", unicodedata.normalize("NFKC", text or "")).strip().lower()


def day(s):
    d = validate.parse_date(s) if s else None
    return d.strftime("%Y-%m-%d") if d else same(s)


def read(tables, validation):
    """The complaints of a file: [{tbl, row, ref, date, category, narrative, fields}]. A row without a number has an empty ref."""
    out = []
    for v, t in zip(validation["tables"], [t for t in tables if t["columns"]]):
        m = v["mapping"]
        story, ref = m.get("crime_additional_information") or m.get("description"), m.get("acknowledgement_no") or m.get("complaint_id")
        if validation.get("layout") != "ncrp" and not (story and ref) or t["kind"] != "table":
            continue
        cols = t["columns"]
        for num, row in zip(t["row_numbers"], t["rows"]):
            f = {c or "column %d" % (i + 1): re.sub(r"^'(?=[=+\-@])", "", x) for i, (c, x) in enumerate(zip(cols, row)) if x}
            if not f.get(story) and not any(pipeline.rules.cell_entities(x, c)[0] for c, x in f.items()):
                continue  # totals, page numbers, signatures
            out.append({"tbl": t["name"], "row": num, "ref": (f.get(ref) or "").strip(), "date": f.get(m.get("complaint_date") or m.get("date"), ""),
                        "category": " / ".join(x for c, x in f.items() if validate.norm(c) in CATEGORY),
                        "narrative": f.get(story, "") if story else "; ".join("%s: %s" % (c, x) for c, x in f.items()), "fields": f})
    return out


def sort(found):
    """Give every row its state: new, known (already there), changed (same number, another text) or twice (again in the same file)."""
    have, texts, seen = {}, {}, set()
    if found:
        for c in store.rows("SELECT id,case_id,ref,refkey,date,narrative FROM complaints"):
            have[c["refkey"]] = c
            texts.setdefault((day(c["date"]), same(c["narrative"])), c)
    for r in found:
        k = key(r["ref"]) or ("text", day(r["date"]), same(r["narrative"]))
        old = have.get(k) if isinstance(k, str) else texts.get(k[1:])
        r["state"] = "twice" if k in seen else "new" if not old else "known" if same(old["narrative"]) == same(r["narrative"]) else "changed"
        r["there"] = {"id": old["id"], "case_id": old["case_id"], "ref": old["ref"]} if old else None
        seen.add(k)
    return found


def check(name, staged):
    """Read a file without keeping it: what is new and what is already in the app."""
    try:
        ok, found, _ = pipeline.checks.run_checks(staged, store.safe_name(name), None)
        if not ok:
            raise ValueError("; ".join("%s: %s" % (c["check"], c["detail"]) for c in found if c["result"] == "fail"))
        tables = pipeline.worker_json("readers", [staged, name.rsplit(".", 1)[-1].lower()])["tables"]
    finally:
        config.Path(staged).unlink(missing_ok=True)
    v = validate.validate(tables, "ncrp")
    if not v["ok"]:
        raise ValueError(v["errors"][0]["message"])
    rows = sort(read(tables, v))
    if not rows:
        raise ValueError("No complaint was found in this file.")
    n = {s: sum(r["state"] == s for r in rows) for s in ("new", "known", "changed", "twice")}
    return {"total": len(rows), **n, "columns": v["tables"][0]["mapping"], "warnings": [w["message"] for w in v["warnings"] if w["code"] not in ("EXTRA_COLUMNS",)][:5],
            "rows": [{k: (r[k][:240] if k == "narrative" else r[k]) for k in ("ref", "date", "category", "narrative", "state", "there")} for r in sorted(rows, key=lambda r: r["state"] == "new")[:300]]}


def save(case_id, sid, tables, validation):
    """Keep the new complaints. Returns (kept, [left out])."""
    out, kept, n = sort(read(tables, validation)), 0, 0
    with store.db() as c:
        for r in out:
            if r["state"] == "new":
                n += 1
                ref = r["ref"] or "AUTO-%d-%d" % (sid, n)
                done = c.execute("INSERT OR IGNORE INTO complaints(case_id,source_id,tbl,row,ref,refkey,date,category,narrative,fields) VALUES(?,?,?,?,?,?,?,?,?,?)",
                                 (case_id, sid, r["tbl"], r["row"], ref, key(ref), r["date"], r["category"], r["narrative"], json.dumps(r["fields"], ensure_ascii=False))).rowcount
                if done:
                    kept += 1
                else:  # another import was a moment faster
                    r["state"] = "known"
    return kept, [r for r in out if r["state"] != "new"]


def daily(name, staged, title, who):
    """A complaint file becomes a new case. If it holds nothing new, no case is made: the case that has its complaints is given back."""
    jobs.room()
    copy = config.STAGING / uuid.uuid4().hex
    shutil.copyfile(staged, copy)
    try:
        r = check(name, copy)
    except Exception:
        config.Path(staged).unlink(missing_ok=True)
        raise
    n = {k: r[k] for k in ("total", "new", "known", "changed", "twice")}
    if not r["new"]:
        config.Path(staged).unlink(missing_ok=True)
        there = [x["there"]["case_id"] for x in r["rows"] if x["there"]]
        return {"case": max(set(there), key=there.count), "source": None, **n}
    stem = re.sub(r"[_\s]+", " ", name.rsplit(".", 1)[0]).strip()
    cid = store.create_case(str(title or "").strip()[:200] or (stem if "ncrp" in stem.lower() else "NCRP " + stem), who, "Complaint file")
    return {"case": cid, "source": pipeline.import_file(cid, name, staged, "data", "ncrp", "rules"), **n}


def typed(d, who):
    """One complaint entered by hand, stored like every other: as a file with its hash, in the case of the day or a named one."""
    text = str(d.get("text") or "").strip()[:20000]
    ref, date, title = str(d.get("number") or "").strip()[:60], str(d.get("date") or "").strip()[:30], str(d.get("title") or "").strip()[:200]
    if len(text) < 5:
        raise ValueError("Enter what was reported.")
    if date and not validate.parse_date(date):
        raise ValueError("The date is not valid. Example: 24-12-2026")
    if ref and not key(ref):
        raise ValueError("The complaint number needs letters or digits.")
    r = sort([{"ref": ref, "date": date, "narrative": text}])[0]
    if r["there"]:
        raise ValueError("%s is already there." % ("Complaint " + r["there"]["ref"]) if ref else "This complaint is already there as %s." % r["there"]["ref"])
    now = datetime.now()
    with LOCK:
        k = "typed_case_" + now.strftime("%Y%m%d")
        cid = None if title else store.get_setting(k)
        if not cid or not store.one("SELECT 1 AS x FROM cases WHERE id=?", cid):
            cid = store.create_case(title or "Complaints " + now.strftime("%d.%m.%Y"), who, "Complaints entered by hand")
            if not title:
                store.set_setting(k, cid)
    ref = ref or "CP-%s-%s" % (now.strftime("%Y%m%d"), uuid.uuid4().hex[:8].upper())
    staged = config.STAGING / uuid.uuid4().hex
    with open(staged, "w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows([COLUMNS[:4], [ref, date or now.strftime("%Y-%m-%d"), str(d.get("category") or "").strip()[:200], text]])
    sid = pipeline.import_file(cid, store.safe_name(ref) + ".csv", staged, "data", "ncrp", "rules", wait=True)
    c = store.one("SELECT id,ref FROM complaints WHERE source_id=?", sid)
    if not c:
        raise ValueError("The complaint could not be stored. See the files of its case.")
    return {"id": c["id"], "ref": c["ref"], "case": cid}


LOCK = pipeline.threading.Lock()


def backup(kind):
    """All complaints in the columns of the page, and behind them the other columns of the original files."""
    rows = store.rows("""SELECT c.*, (SELECT GROUP_CONCAT(s.url, ' ') FROM sites s JOIN site_complaints x ON x.site_id=s.id WHERE x.complaint_id=c.id) AS sites
        FROM complaints c ORDER BY c.id""")
    extra = []
    for r in rows:
        own = {r["ref"], r["date"], r["narrative"]}
        r["more"] = {c: x for c, x in json.loads(r["fields"] or "{}").items() if x not in own and validate.norm(c) not in CATEGORY + ("websites",) and not (r["narrative"] or "").startswith(c + ": ")}
        extra += [c for c in r["more"] if c not in extra]
    head = COLUMNS + extra
    body = [[r["ref"], r["date"], r["category"], r["narrative"], r["sites"] or ""] + [r["more"].get(c, "") for c in extra] for r in rows]
    return sheet(kind, head, body)


def template(kind):
    return sheet(kind, COLUMNS[:4], [])


def sheet(kind, head, body):
    if kind == "csv":
        f = io.StringIO()
        # a spreadsheet would run a cell that starts like a formula; the apostrophe is taken away again when the file is read
        csv.writer(f).writerows([head] + [["'" + str(x) if re.match(r"[=+\-@\t]", str(x)) else x for x in r] for r in body])
        return f.getvalue().encode("utf-8-sig")
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter
    w = Workbook()
    s = w.active
    s.title = "Complaints"
    for i, r in enumerate([head] + body, 1):
        for j, x in enumerate(r, 1):
            c = s.cell(i, j)
            c.value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(x or ""))[:32000]
            c.data_type, c.number_format = "s", "@"  # long numbers keep all their digits, and no cell becomes a formula
    for j, h in enumerate(head, 1):
        s.cell(1, j).font = Font(bold=True)
        s.column_dimensions[get_column_letter(j)].width = {"What was reported": 80, "Number": 24, "Date": 20, "Category": 40}.get(h, 22)
    for i in range(2, 502 if not body else 2):  # the empty template: number and date stay text
        s.cell(i, 1).number_format = s.cell(i, 2).number_format = "@"
    s.freeze_panes = "A2"
    f = io.BytesIO()
    w.save(f)
    return f.getvalue()


def prepare():
    """Once: older data without number keys. Of complaints with the same number the first one stays."""
    with store.db() as c:
        if "refkey" not in {r[1] for r in c.execute("PRAGMA table_info(complaints)")}:
            c.execute("ALTER TABLE complaints ADD COLUMN refkey TEXT DEFAULT ''")
        have, gone = {r[0] for r in c.execute("SELECT refkey FROM complaints WHERE refkey<>''")}, []
        for i, case, sid, tbl, row, ref in c.execute("SELECT id,case_id,source_id,tbl,row,ref FROM complaints WHERE refkey='' OR refkey IS NULL ORDER BY id").fetchall():
            if re.fullmatch(r"row \d+", ref or "") or not key(ref):
                ref = "AUTO-%d-%d" % (sid or 0, i)
                c.execute("UPDATE complaints SET ref=? WHERE id=?", (ref, i))
            if key(ref) in have:
                gone.append((case, i, ref, sid, tbl, row))
                continue
            have.add(key(ref))
            c.execute("UPDATE complaints SET refkey=? WHERE id=?", (key(ref), i))
        for case, i, ref, sid, tbl, row in gone:
            first = c.execute("SELECT id FROM complaints WHERE refkey=?", (key(ref),)).fetchone()[0]
            c.execute("UPDATE tickets SET complaint_id=? WHERE complaint_id=?", (first, i))
            c.execute("DELETE FROM site_complaints WHERE complaint_id=?", (i,))
            c.execute("DELETE FROM entities WHERE source_id=? AND tbl=? AND row=?", (sid, tbl, row))
            c.execute("DELETE FROM complaints WHERE id=?", (i,))
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_ref ON complaints(refkey) WHERE refkey<>''")
    for case, i, ref, *_ in gone:
        store.audit(case, "system", "duplicate_complaint_removed", {"number": ref, "complaint": i})
    return len(gone)
