"""The import flow of the diagram, one recorded step at a time:

folder -> file checks -> model selection -> data validator -> rules -> model fallback -> store as JSON
"""
import json
import os
import re
import subprocess
import threading
import uuid
from pathlib import Path

from . import graph, checks, config, llm, rules, store, validate, tuning

LLM_CAP = 60  # distinct unexplained cells sent to the model per source
STEPS = [("folder", "Case folder"), ("checks", "File checks"), ("model", "Model selection"), ("validator", "Data validator"),
         ("rules", "First layer: rules"), ("llm", "Fallback: model"), ("store", "Store results as JSON")]
BUSY = threading.Semaphore(2)


def worker(module, args=(), stdin=None, timeout=300):
    try:
        return subprocess.run([config.worker_python(), "-m", "app.workers." + module, *map(str, args)], input=stdin, cwd=config.ROOT,
                              env=config.worker_env(), capture_output=True, text=True, encoding="utf-8", timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError("Processing took longer than %d seconds and was stopped." % timeout)


class Trouble(RuntimeError):
    """A failure in plain words, with a one-line solution when there is one."""

    def __init__(self, error, fix=""):
        super().__init__(error + (" Solution: " + fix if fix else ""))
        self.error, self.fix = error, fix


def read_database(job, timeout=300):
    """Read from a database. Only a missing answer or a broken line is tried again, never a refused login."""
    return tuning.again("database", lambda: worker_json("dbpull", stdin=json.dumps(job), timeout=timeout), lambda e: bool(re.search(r"did not answer in time|Nothing answers|broke off|closed the connection|reset", getattr(e, "error", ""))))


def own_file(path):
    """The app's own database holds password hashes and every case: it is never read as if it were a source."""
    p = str(path or "").strip().strip('"')
    if p.startswith(("\\\\", "//")):
        raise Trouble("A file on another computer cannot be opened.", "Copy the file to this computer first.")
    try:
        full = Path(p).resolve() if p else None
    except (OSError, ValueError, RuntimeError):
        full = None
    if full and (full == config.DATA or config.DATA in full.parents):
        raise Trouble("This file belongs to the app itself.", "Choose the database of the other system.")


def worker_json(module, args=(), stdin=None, timeout=300):
    """Run a worker that writes its result to a file."""
    if module == "dbpull":
        own_file(json.loads(stdin or "{}").get("path"))
    out = config.DATA / "tmp" / (uuid.uuid4().hex + ".json")
    try:
        r = worker(module, [*args, out], stdin, timeout)
        if not out.exists():
            raise RuntimeError("The reader process stopped unexpectedly. " + r.stderr.strip()[-300:])
        res = json.loads(out.read_text(encoding="utf-8"))
    finally:
        out.unlink(missing_ok=True)
    if not res["ok"]:
        raise Trouble(res["error"], res.get("fix") or "")
    return res


def seal(case_id, source_id, files):
    """files: [(name, path, sha256)]. Returns an error text or None."""
    d = store.case_dir(case_id)
    job = {"op": "seal", "vault": str(d / "vault"), "keys": str(config.KEYS), "source": source_id,
           "files": [{"name": n, "path": str(p), "sha256": h} for n, p, h in files]}
    r = worker("seal", stdin=json.dumps(job))
    try:
        res = json.loads(r.stdout)
    except ValueError:
        res = {"ok": False, "error": r.stderr[-300:]}
    if not res["ok"]:
        return res["error"]
    store.update("sources", source_id, sealed=1)
    store.audit(case_id, "system", "originals_sealed", {"source": source_id, "files": len(files)})
    for _, p, _ in files:
        os.chmod(p, 0o444)
    return None


class Steps:
    def __init__(self, source_id):
        self.id, self.s = source_id, [{"key": k, "label": l, "state": "waiting", "detail": ""} for k, l in STEPS]
        self.save()

    def set(self, key, state, detail=""):
        next(x for x in self.s if x["key"] == key).update(state=state, detail=detail)
        self.save()

    def save(self):
        store.update("sources", self.id, steps=self.s)


def new_source(case_id, name, kind, folder, template, mode, path=""):
    return store.run("INSERT INTO sources(case_id,name,kind,folder,path,status,template,mode,created) VALUES(?,?,?,?,?,?,?,?,?)",
                     case_id, name, kind, folder, str(path), "processing", template, mode, store.now())


def check_request(case_id, folder, template, mode):
    store.case_dir(case_id)
    if folder not in config.IMPORT_FOLDERS + store.extra_folders(case_id):
        raise ValueError("Unknown folder.")
    if template not in validate.TEMPLATES:
        raise ValueError("Unknown layout.")
    if mode not in ("rules", "local", "cloud"):
        raise ValueError("Choose rules only, local model or cloud model.")


def import_file(case_id, name, staged, folder, template, mode, custom=None, wait=False):
    check_request(case_id, folder, template, mode)
    name = store.safe_name(name)
    sid = new_source(case_id, name, "file", folder, template, mode)
    store.update("sources", sid, again={"staged": str(staged), "custom": custom or []})
    return _start(_file_job, wait, case_id, sid, name, staged, folder, template, mode, custom)


def import_db(case_id, conn, template, mode, custom=None, wait=False):
    check_request(case_id, "collections", template, mode)
    label = "%s: %s" % (conn["kind"], conn["table"])
    sid = new_source(case_id, label, "database", "collections", template, mode)
    return _start(_db_job, wait, case_id, sid, label, conn, template, mode, custom)


def resume():
    """After a restart: an import that was cut off starts again from the received file, once."""
    for s in store.rows("SELECT * FROM sources WHERE status='processing' AND kind<>'capture'"):
        try:
            a = json.loads(s["again"] or "{}")
            staged = config.Path(a["staged"])
            old = config.Path(s["path"]) if s["path"] else None
            if not staged.is_file() and old and old.is_file():  # it had already been moved into the case
                if store.sha256_file(old) != s["sha256"]:
                    raise ValueError("The file was changed while the app was closed.")
                os.chmod(old, 0o644)
                os.replace(old, staged)
            if not staged.is_file():
                raise ValueError("The file is no longer there.")
        except (ValueError, KeyError, TypeError, OSError) as e:
            st = json.loads(s["steps"] or "[]")
            for x in st:
                if x["state"] in ("running", "waiting"):
                    x.update(state="error", detail="The app was closed during this import. Import it again.")
                    break
            store.update("sources", s["id"], status="failed", steps=st, again="")
            store.audit(s["case_id"], "system", "import_failed", {"source": s["id"], "error": str(e) if str(e) != "'staged'" else "The app was closed during this import."})
            continue
        for t in ("entities", "remarks", "complaints"):
            store.run("DELETE FROM %s WHERE source_id=?" % t, s["id"])
        graph.forget(s["id"])
        vault = store.case_dir(s["case_id"]) / "vault" / str(s["id"])
        for p in vault.glob("*") if vault.is_dir() else []:
            os.chmod(p, 0o600)
            p.unlink()
        if vault.is_dir():
            vault.rmdir()
        store.update("sources", s["id"], path="", sealed=0, again="")
        store.audit(s["case_id"], "system", "import_resumed", {"source": s["id"], "name": s["name"]})
        _start(_file_job, False, s["case_id"], s["id"], s["name"], staged, s["folder"], s["template"], s["mode"], a["custom"])


def _start(fn, wait, case_id, sid, *a):
    st = Steps(sid)

    def go():
        with BUSY:
            try:
                fn(st, case_id, sid, *a)
            except Exception as e:
                for s in st.s:
                    if s["state"] == "running":
                        st.set(s["key"], "error", str(e))
                        break
                store.update("sources", sid, status="failed", validation={"ok": False, "errors": [{"code": "FAILED", "message": str(e)}], "warnings": []})
                store.audit(case_id, None, "import_failed", {"source": sid, "error": str(e)})
    if wait:
        go()
    else:
        threading.Thread(target=go, daemon=True).start()
    return sid


def _file_job(st, case_id, sid, name, staged, folder, template, mode, custom):
    d = store.case_dir(case_id)
    st.set("folder", "ok", "cases/%s/%s" % (d.name, folder))
    st.set("checks", "running")
    sha0 = store.sha256_file(staged)
    dup = store.one("SELECT name FROM sources WHERE case_id=? AND sha256=? AND id<>?", case_id, sha0, sid)
    ok, found, sha = checks.run_checks(staged, name, dup and dup["name"])
    dest = store.free_path(d / (folder if ok else "quarantine"), name if ok else name + ".quarantined")
    os.replace(staged, dest)
    store.update("sources", sid, checks=found, sha256=sha, size=dest.stat().st_size, path=str(dest))
    if not ok:
        why = "; ".join("%s: %s" % (c["check"], c["detail"]) for c in found if c["result"] == "fail")
        st.set("checks", "error", why)
        store.update("sources", sid, status="quarantined")
        store.audit(case_id, None, "file_quarantined", {"source": sid, "name": name, "sha256": sha, "reason": why})
        return
    st.set("checks", "ok", "%d checks, SHA-256 %s…" % (len(found), sha[:12]))
    store.audit(case_id, None, "file_received", {"source": sid, "name": name, "sha256": sha})
    err = seal(case_id, sid, [(name, dest, sha)])
    _model_step(st, mode)
    st.set("validator", "running")
    tables = worker_json("readers", [dest, name.rsplit(".", 1)[-1].lower()])["tables"]
    _finish(st, case_id, sid, name, tables, template, mode, custom, err)


def _db_job(st, case_id, sid, label, conn, template, mode, custom):
    d = store.case_dir(case_id)
    st.set("folder", "ok", "cases/%s/collections" % d.name)
    st.set("checks", "running", "Reading from the database")
    data = read_database(conn)["data"]
    dest = store.free_path(d / "collections", store.safe_name(label.replace(": ", "_")) + ".json")
    dest.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    sha = store.sha256_file(dest)
    found = [{"check": "Read-only connection", "result": "pass", "detail": "%s, table %s" % (conn["kind"], conn["table"])},
             {"check": "Rows read", "result": "pass", "detail": str(len(data["rows"]))},
             {"check": "SHA-256", "result": "pass", "detail": sha + " (of the saved snapshot)"}]
    store.update("sources", sid, checks=found, sha256=sha, size=dest.stat().st_size, path=str(dest))
    st.set("checks", "ok", "Snapshot saved, SHA-256 %s…" % sha[:12])
    store.audit(case_id, None, "database_snapshot", {"source": sid, "from": {k: conn.get(k) for k in ("kind", "host", "database", "path", "table")}, "sha256": sha})
    err = seal(case_id, sid, [(dest.name, dest, sha)])
    _model_step(st, mode)
    st.set("validator", "running")
    _finish(st, case_id, sid, label, [data], template, mode, custom, err)


def _model_step(st, mode):
    if mode == "rules":
        st.set("model", "ok", "Rules only, no model")
    else:
        c = llm.get()[mode]
        st.set("model", "ok", "%s model %s" % (mode.capitalize(), c["model"] or "(no name set)"))


def _finish(st, case_id, sid, name, tables, template, mode, custom, seal_error):
    v = validate.validate(tables, template, custom)
    if seal_error:
        v["warnings"].append({"code": "NOT_SEALED", "message": "The original is stored but not encrypted: " + seal_error})
    store.update("sources", sid, validation=v)
    if not v["ok"]:
        st.set("validator", "error", v["errors"][0]["message"])
        store.update("sources", sid, status="invalid")
        store.audit(case_id, None, "validation_failed", {"source": sid, "errors": v["errors"]})
        return
    st.set("validator", "ok", "%d row(s), %d warning(s)" % (sum(t["rows"] for t in v["tables"]), len(v["warnings"])))
    analyse(st, case_id, sid, name, tables, mode, v)


def analyse(st, case_id, sid, name, tables, mode, validation):
    st.set("rules", "running")
    ents, open_cells, n_cells = [], {}, 0
    for t in tables:
        for num, row in zip(t["row_numbers"], t["rows"]):
            for j, val in enumerate(row):
                if not val:
                    continue
                n_cells += 1
                col = t["columns"][j] if j < len(t["columns"]) and t["columns"][j] else "column %d" % (j + 1)
                doc = t["kind"] == "document"
                found, known = rules.cell_entities(val, None if doc else col)
                for e in found:
                    ents.append({"tbl": t["name"], "row": num, "col": col, "origin": "rule", "role": "" if doc else rules.role(rules.spoken(rules.refang(val)), e, col), **e})
                if not found and not known:
                    open_cells.setdefault(val, []).append((t["name"], num, col))
    st.set("rules", "ok", "%d identifiers in %d cells; %d cells not explained" % (len(ents), n_cells, sum(map(len, open_cells.values()))))

    remarks, rejected, error, asked, missed = [], 0, None, 0, 0
    stories = {}  # complaint narratives: the model also reads those the rules did explain, to catch what they missed
    if mode != "rules":
        for v, t in zip(validation["tables"], [t for t in tables if t["columns"]]):
            col = v["mapping"].get("crime_additional_information") or v["mapping"].get("description")
            for num, row in zip(t["row_numbers"], t["rows"]) if col else ():
                val = row[t["columns"].index(col)]
                if val and val not in open_cells:
                    stories.setdefault(val, []).append((t["name"], num, col))
    todo = sorted(open_cells, key=lambda v: (not re.search(r"\s", v), open_cells[v][0][1]))  # sentences first
    if mode == "rules":
        st.set("llm", "skipped", "Rules only was selected" if todo else "Nothing left to explain")
    elif not todo:
        st.set("llm", "skipped", "Rules explained every cell")
    for i, val in enumerate(todo):
        places, status, remark, found = open_cells[val], "", "", []
        if mode == "rules":
            status, remark = "rules_only", "No known format found by the rules. No model was selected."
        elif error:
            status, remark = "model_error", "Rules found nothing and the model did not run: " + error
        elif asked >= LLM_CAP:
            status, remark = "not_sent", "Rules found nothing. Not sent to the model: the limit of %d cells per source was reached." % LLM_CAP
        else:
            st.set("llm", "running", "Cell %d of %d" % (i + 1, min(len(todo), LLM_CAP)))
            asked += 1
            try:
                found, bad = llm.extract(mode, val)
                rejected += bad
                if not found:
                    status, remark = "nothing_found", "Nothing found: neither the rules nor the model recognised anything here."
            except ValueError as e:
                status, remark = "model_error", "Rules found nothing. " + str(e)
            except RuntimeError as e:
                missed += 1
                error = str(e) if missed >= 3 or "refused" in str(e).lower() or "HTTP 4" in str(e) or "is set" in str(e) else None
                status, remark = "model_error", "Rules found nothing and the model did not answer: " + str(e)
            else:
                missed = 0
        for tbl, row, col in places:
            for e in found:
                ents.append({"tbl": tbl, "row": row, "col": col, "origin": mode + "_model", **e})
            if remark:
                remarks.append({"tbl": tbl, "row": row, "col": col, "text": val[:500], "status": status, "remark": remark})
    for i, (val, places) in enumerate(stories.items()):
        if error or asked >= LLM_CAP:
            break
        st.set("llm", "running", "Reading complaint %d of %d" % (i + 1, min(len(stories), LLM_CAP)))
        asked += 1
        try:
            found, bad = llm.extract(mode, val)
        except ValueError:
            continue
        except RuntimeError as e:
            missed += 1
            if missed >= 3 or "refused" in str(e).lower() or "HTTP 4" in str(e) or "is set" in str(e):
                error = str(e)
                break
            continue
        missed = 0
        rejected += bad
        for tbl, row, col in places:
            have = [e["raw"] for e in ents if (e["tbl"], e["row"], e["col"]) == (tbl, row, col)]
            ents.extend({"tbl": tbl, "row": row, "col": col, "origin": mode + "_model", **e} for e in llm.fresh(found, have))
    if mode != "rules" and (todo or stories):
        n = sum(1 for e in ents if e["origin"] != "rule")
        st.set("llm", "error" if error else "ok", error or "%d cells asked, %d identifiers found, %d invented values rejected" % (asked, n, rejected))

    st.set("store", "running")
    from . import intake
    n, left = intake.save(case_id, sid, tables, validation)
    if left:  # a complaint is counted and linked once, so nothing of a repeated row is kept beside the original file
        away = {(r["tbl"], r["row"]) for r in left}
        ents, remarks = [[x for x in l if (x["tbl"], x["row"]) not in away] for l in (ents, remarks)]
        changed = [r["ref"] for r in left if r["state"] == "changed"]
        validation["warnings"].append({"code": "ALREADY_THERE", "message": "%d complaint(s) left out, because they are already in the app.%s" % (
            len(left), " With another text: %s." % ", ".join(changed[:20]) if changed else "")})
        store.update("sources", sid, validation=validation)
    if mode != "rules" and not error and asked < LLM_CAP:
        store.run("UPDATE complaints SET read_by=? WHERE source_id=?", mode, sid)
    save_results(case_id, sid, name, ents, remarks, validation, {"complaints": n, "left_out": [{"ref": r["ref"], "state": r["state"], "there": r["there"]} for r in left[:300]], "left_out_all": len(left), "cells": n_cells, "rule_entities": sum(e["origin"] == "rule" for e in ents),
                 "model_entities": sum(e["origin"] != "rule" for e in ents), "remarks": len(remarks), "model_cells_asked": asked,
                 "model_values_rejected": rejected, "model_error": error})
    st.set("store", "ok", "results/source_%d.json" % sid)
    store.update("sources", sid, status="processed")
    store.audit(case_id, None, "source_processed", {"source": sid, "entities": len(ents), "remarks": len(remarks)})


def read_stories(case_id, ids, mode, progress=lambda t: None):
    """Let the model read complaint narratives it has not seen yet. Returns (read, found, error)."""
    todo = [c for c in store.rows("SELECT * FROM complaints WHERE case_id=? AND read_by='' ORDER BY id", case_id) if c["id"] in ids and c["narrative"]][:LLM_CAP]
    found = 0
    for i, c in enumerate(todo):
        progress("Complaint %d of %d" % (i + 1, len(todo)))
        try:
            items, _ = llm.extract(mode, c["narrative"])
        except ValueError:
            items = []
        except RuntimeError as e:
            return i, found, str(e)
        have = [r["raw"] for r in store.rows("SELECT raw FROM entities WHERE source_id=? AND tbl=? AND row=?", c["source_id"], c["tbl"], c["row"])]
        new = llm.fresh(items, have)
        for e in new:
            at = c["narrative"].lower().find(e["value"].lower())
            store.run("INSERT INTO entities(case_id,source_id,tbl,row,col,type,value,raw,origin,confidence,note,role) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", case_id, c["source_id"], c["tbl"], c["row"], "narrative",
                      e["type"], e["value"], e["raw"], mode + "_model", e["confidence"], e["note"], rules.role(c["narrative"], {"start": at}, None))
        found += len(new)
        store.run("UPDATE complaints SET read_by=? WHERE id=?", mode, c["id"])
    return len(todo), found, None


def save_results(case_id, sid, name, ents, remarks, validation, stats):
    named = {(e["tbl"], e["row"], e["value"].split(":", 1)[1]): e["value"] for e in ents if e["type"] == "social" and ":" in e["value"]}
    for e in ents:  # "@name" beside "telegram:name" in the same row is one account
        if e["type"] == "social" and e["value"].startswith("@"):
            e["value"] = named.get((e["tbl"], e["row"], e["value"][1:].lower()), e["value"])
    with store.db() as c:
        c.executemany("INSERT INTO entities(case_id,source_id,tbl,row,col,type,value,raw,origin,confidence,note,role) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                      [(case_id, sid, e["tbl"], e["row"], e["col"], e["type"], e["value"], e["raw"], e["origin"], e["confidence"], e.get("note", ""), e.get("role", "")) for e in ents])
        c.executemany("INSERT INTO remarks(case_id,source_id,tbl,row,col,text,status,remark) VALUES(?,?,?,?,?,?,?,?)",
                      [(case_id, sid, r["tbl"], r["row"], r["col"], r["text"], r["status"], r["remark"]) for r in remarks])
    store.update("sources", sid, stats=stats)
    src = store.one("SELECT id,name,kind,sha256,size,template,mode,checks,created FROM sources WHERE id=?", sid)
    src["checks"] = json.loads(src["checks"])
    doc = {"format": "patrol-result-1", "case": case_id, "source": src, "validation": validation, "stats": stats,
           "entities": [{"table": e["tbl"], "row": e["row"], "column": e["col"], "type": e["type"], "value": e["value"], "as_written": e["raw"],
                         "found_by": e["origin"], "confidence": e["confidence"], "note": e.get("note", ""), "belongs_to": e.get("role", "")} for e in ents],
           "remarks": [{"table": r["tbl"], "row": r["row"], "column": r["col"], "text": r["text"], "status": r["status"], "remark": r["remark"]} for r in remarks]}
    p = store.case_dir(case_id) / "results" / ("source_%d.json" % sid)
    p.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")


def source_files(src):
    """[(name, path)] of the originals of a source, matching the names in its sealed hash list."""
    p = config.Path(src["path"])
    if src["kind"] != "capture":
        return [(src["name"] if src["kind"] == "file" else p.name, p)]
    man = store.case_dir(src["case_id"]) / "vault" / str(src["id"]) / "hashes.json"
    return [(f["name"], p / f["name"]) for f in json.loads(man.read_text(encoding="utf-8"))["files"]] if man.exists() else []


def verify_case(case_id):
    d, out = store.case_dir(case_id), []
    for s in store.rows("SELECT * FROM sources WHERE case_id=? AND status<>'processing' ORDER BY id", case_id):
        r = {"source": s["id"], "name": s["name"]}
        if not s["sealed"]:
            out.append({**r, "state": "not_sealed" if s["status"] != "quarantined" else "quarantined"})
            continue
        job = {"op": "verify", "vault": str(d / "vault"), "keys": str(config.KEYS), "source": s["id"], "quarantine": str(d / "quarantine"),
               "files": [{"name": n, "path": str(p)} for n, p in source_files(s)]}
        try:
            res = json.loads(worker("seal", stdin=json.dumps(job)).stdout)
        except ValueError:
            res = {"ok": False, "error": "The verifier stopped unexpectedly"}
        if not res["ok"]:
            out.append({**r, "state": "error", "detail": res["error"]})
            continue
        bad = [f for f in res["files"] if not f["vault"] or f["working"] != "ok"]
        state = "bad_signature" if not res["signature"] else "vault_damaged" if any(not f["vault"] for f in bad) else "repaired" if bad else "ok"
        out.append({**r, "state": state, "files": len(res["files"]), "problems": bad})
    _, broken = store.read_audit(case_id)
    store.audit(case_id, None, "integrity_check", {"sources": len(out), "problems": [x["name"] for x in out if x["state"] not in ("ok", "quarantined", "not_sealed")], "audit_broken_at": broken})
    return {"sources": out, "audit_broken_at": broken}
