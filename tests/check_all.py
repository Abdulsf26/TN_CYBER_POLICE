#!/usr/bin/env python3
"""Check the whole app one item at a time, on a fresh copy with its own empty data folder.

    .venv/bin/python tests/check_all.py            (Windows: .venv\\Scripts\\python tests\\check_all.py)

Results go to the screen and to CHECKLIST_RESULTS.md. Your own cases are not touched.
"""
import base64
import csv
import hashlib
import http.server
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
S, PORT = ROOT / "demo" / "samples", 8791
B = "http://127.0.0.1:%d/api/" % PORT
results, tok = [], {}
ADMIN_PASSWORD = "test-admin-password-2026"


def call(m, p, b=None, who="admin", raw=None, head=None):
    h = {"X-App": "patrol", **({"X-Token": tok[who]} if who in tok else {}), **(head or {})}
    d = raw if raw is not None else json.dumps(b or {}).encode() if m != "GET" else None
    try:
        x = urllib.request.urlopen(urllib.request.Request(B + p, data=d, method=m, headers=h), timeout=180).read()
        try:
            return json.loads(x)
        except ValueError:
            return x
    except urllib.error.HTTPError as e:
        try:
            return {"HTTP": e.code, **json.loads(e.read())}
        except ValueError:
            return {"HTTP": e.code}


def ok(ref, what, good, seen=""):
    results.append((ref, what, bool(good), str(seen)))
    print("%s  %-18s %s%s" % ("PASS" if good else "FAIL", ref, what, "" if good else "   <- " + str(seen)[:400]), flush=True)


def until(fn, t=600, gap=1):
    end = time.time() + t
    while time.time() < end:
        r = fn()
        if r:
            return r
        time.sleep(gap)
    return None


def upload(case, name, template="any", folder="data", mode="rules", data=None):
    sid = call("PUT", "cases/%s/import?name=%s&template=%s&folder=%s&mode=%s" % (case, name, template, folder, mode), raw=data if data is not None else (S / name).read_bytes())
    if "id" not in sid:
        return sid
    return until(lambda: (lambda s: s if s["status"] != "processing" else None)(call("GET", "sources/%d" % sid["id"])), 180)


def finish(batch):
    return until(lambda: (lambda r: r if r and all(x["status"] not in ("queued", "running") for x in r) else None)(call("GET", "runs?batch=" + batch)), 900, 2)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def signed(sums, sig, pub):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        Ed25519PublicKey.from_public_bytes(base64.b64decode(pub)).verify(base64.b64decode(sig), sums)
        return True
    except Exception:
        return False


class Model(http.server.BaseHTTPRequestHandler):
    """A stand-in language model that also invents a value, to prove that inventions are dropped."""
    def log_message(self, *a):
        pass

    def do_POST(self):
        q = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        text = json.dumps(q)
        out = {"items": [{"type": "person_name", "value": "Karthik Demo"}, {"type": "phone", "value": "9999999999"}]}
        Model.asked.append(text)
        r = json.dumps({"choices": [{"message": {"content": json.dumps(out)}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(r)))
        self.end_headers()
        self.wfile.write(r)


Model.asked = []


def access(data):
    p = call("GET", "status", who="nobody")
    ok("Access", "Nothing is readable without sign-in", p.get("HTTP") == 401, p)
    h = call("GET", "hello", who="nobody")
    fixed = call("POST", "login", {"name": "admin", "password": "admin"}, "nobody")
    created = call("POST", "first-admin", {"name": "admin", "password": ADMIN_PASSWORD}, "nobody")
    tok["admin"] = created.get("token")
    for n in ("analyst", "viewer"):
        tok[n] = call("POST", "login", {"name": n, "password": "practice-only"}, "nobody").get("token")
    ok("Access", "Fresh setup has no shared admin password and creates the first admin", h.get("first_run") and not fixed.get("token") and tok["admin"], h)
    ok("Access", "Viewer, analyst and administrator can sign in", all(tok.values()))
    ok("Access", "A viewer cannot create a case", call("POST", "cases", {"title": "x"}, "viewer").get("HTTP") == 403)
    ok("Access", "An analyst cannot change the rules", call("POST", "rules", {}, "analyst").get("HTTP") == 403)
    r = urllib.request.Request(B + "cases", data=b"{}", method="POST", headers={"X-Token": tok["admin"]})
    try:
        urllib.request.urlopen(r)
        bad = True
    except urllib.error.HTTPError as e:
        bad = e.code != 403
    ok("Access", "Requests from other websites are refused", not bad)
    ok("Access", "A short password is refused", call("POST", "users", {"informed": True, "name": "t1", "password": "abc", "role": "viewer"}).get("HTTP") == 400)
    call("POST", "users", {"informed": True, "name": "locktest", "password": "long-enough-1", "role": "viewer"})
    for _ in range(6):
        r = call("POST", "login", {"name": "locktest", "password": "wrong"}, "nobody")
    r = call("POST", "login", {"name": "locktest", "password": "long-enough-1"}, "nobody")
    ok("Access", "The account locks after repeated wrong passwords", "token" not in r, r)
    h = call("GET", "hello", who="nobody")
    ok("Access", "Admin setup closes after one account is created", h["first_run"] is False and h["temporary"] is False and h["app"] == "cyber-patrol", h)
    ok("Access", "Changing a password needs the present one", call("POST", "password", {"old": "wrong", "new": "another-pass-1"}, "viewer").get("HTTP") == 400)
    ok("Access", "A user changes the own password", call("POST", "password", {"old": "practice-only", "new": "another-pass-1"}, "viewer").get("HTTP") is None)
    x = call("POST", "login", {"name": "viewer", "password": "another-pass-1"}, "nobody")
    ok("Access", "The new password works", "token" in x, x)
    tok["viewer"] = x.get("token")
    call("POST", "password", {"old": "another-pass-1", "new": "practice-only"}, "viewer")
    tok["viewer"] = call("POST", "login", {"name": "viewer", "password": "practice-only"}, "nobody").get("token")
    db = sqlite3.connect(data / "app.db" if (data / "app.db").exists() else next(data.glob("*.db")))
    ok("Access", "Passwords are stored only as salted hashes", all("practice-only" not in str(x) for x in db.execute("SELECT * FROM users")))


def imports(data):
    c = call("POST", "cases", {"title": "Check import", "purpose": "Test"})["id"]
    d = data / "cases" / c
    ok("Diagram 1", "New case makes a DATE_TIME_ID folder", re.fullmatch(r"\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d_[0-9A-F]{6}", c), c)
    ok("Diagram 1", "Folders data, screenshots, files, collections exist", all((d / x).is_dir() for x in ("data", "screenshots", "files", "collections")))
    call("POST", "cases/%s/folders" % c, {"name": "extra"})
    ok("Diagram 1", "More folders can be added", (d / "extra").is_dir())
    x = upload(c, "call_records.xlsx", "cdr")
    ok("Diagram 2", "Excel import", x["status"] == "processed" and x["stats"]["rule_entities"] > 0, x["stats"])
    x = upload(c, "upi_transactions.csv", "upi")
    ok("Diagram 2", "CSV import", x["status"] == "processed" and x["stats"]["rule_entities"] > 0, x["stats"])
    r = call("POST", "cases/%s/db/tables" % c, {"kind": "sqlite", "path": str(S / "bank_records.db")})
    ok("Diagram 2", "Database asks for its settings and lists tables", "beneficiaries" in str(r), r)
    call("POST", "cases/%s/db/import" % c, {"kind": "sqlite", "path": str(S / "bank_records.db"), "table": "beneficiaries", "template": "any", "mode": "rules"})
    x = until(lambda: next((s for s in call("GET", "cases/" + c)["sources"] if s["kind"] == "db" and s["status"] == "processed" or s["name"].endswith("beneficiaries") and s["status"] == "processed"), None), 60)
    ok("Diagram 2", "Database table imported as a hashed snapshot", x and x["sha256"], x)
    x = upload(c, "invoice.pdf", folder="files")
    ok("Diagram 3", "A program renamed to .pdf is caught by its magic bytes and quarantined", x["status"] == "quarantined", x["status"])
    x = upload(c, "eicar.txt", data=(r"X5O!P%@AP[4\PZX54(P^)7CC)7}$" + "EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*").encode())
    ok("Diagram 3", "The standard antivirus test file is quarantined", x.get("status") == "quarantined", x.get("status"))
    x = upload(c, "call_records_wrong_columns.csv", "cdr")
    ok("Diagram 5", "Wrong columns stop the import with a clear error", x["status"] == "invalid" and "column" in json.dumps(x["validation"]).lower(), x["validation"])
    x = upload(c, "chat_screenshot.png", folder="screenshots")
    ok("Diagram 6", "Identifiers are read from a screenshot", x["status"] == "processed" and x["stats"]["rule_entities"] > 0, x["stats"])
    m = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=m.serve_forever, daemon=True).start()
    call("POST", "model", {"mode": "local", "url": "http://127.0.0.1:%d/v1" % m.server_port, "model": "stand-in"})
    csvb = b"note\r\ncall Karthik Demo about the parcel he promised\r\nzzqx unexplained words here\r\npay to seller@okaxis or +91 98400 11223\r\n"
    x = upload(c, "notes.csv", mode="local", data=csvb)
    vals = {(e["type"], e["value"], e["origin"]) for e in x["entities"]}
    ok("Diagram 4/6", "Known formats are found by rules", ("upi", "seller@okaxis", "rule") in vals and ("phone", "+919840011223", "rule") in vals, vals)
    ok("Diagram 4/6", "The local model is asked only about unexplained cells", Model.asked and not any("seller@okaxis" in a for a in Model.asked), len(Model.asked))
    ok("Diagram 4/6", "A value the model invented is dropped, a real one is kept", ("person_name", "Karthik Demo") in {v[:2] for v in vals} and not any("9999999999" in v[1] for v in vals), vals)
    ok("Diagram 6", "Cells nobody can explain are remarked", any("zzqx" in r["text"] for r in call("GET", "cases/%s/remarks" % c)), "")
    ok("Diagram 7", "Results are stored as JSON", list((d / "results").glob("source_*.json")))
    ok("Diagram 8", "Records with shared identifiers are linked", any(len(x["sources"]) > 1 for x in call("GET", "cases/%s/links" % c)["shared"]))
    f = next(p for p in (d / "data").glob("**/*") if p.is_file() and "upi" in p.name)
    os.chmod(f, 0o600)
    f.write_bytes(f.read_bytes() + b"tampered")
    v = call("POST", "cases/%s/verify" % c)
    ok("Evidence", "An altered working file is detected and restored from the encrypted vault", any(s["state"] == "repaired" for s in v["sources"]) and sha(f.read_bytes()) == sha((S / "upi_transactions.csv").read_bytes()), v)
    log = next((d / "logs").glob("audit*"))
    lines = log.read_bytes()
    log.write_bytes(lines.replace(b"case_created", b"case_creatad", 1))
    a = call("GET", "cases/%s/audit" % c)
    ok("Evidence", "A changed log entry breaks the hash chain", a["broken_at"], a["broken_at"])
    log.write_bytes(lines)


def captures(data):
    c = call("POST", "cases", {"title": "Check capture", "purpose": "Test"})["id"]
    bad = ["file:///etc/passwd", "ftp://a.test/x", "http://user:pw@chennai-books.test/", "http://127.0.0.1:%d/" % PORT, "http://169.254.169.254/latest/meta-data/", "http://10.0.0.1/"]
    r = call("POST", "cases/%s/captures" % c, {"urls": " ".join(bad), "purpose": "t"})
    ok("Capture safety", "File, FTP and embedded-password addresses are refused", len(r["errors"]) >= 3, r)
    for j in r["requested"]:
        call("POST", "captures/%d/approve" % j)
    want = {"kyc-verify-desk": None}
    hosts = {"missing-site.invalid": "dns_failure", "members-forum.test": "login_required", "bot-check.test": "captcha", "auto-check.test": "ok", "geo-stream.test": "geo_blocked", "denied-shop.test": "access_denied", "down-shop.test": "page_unavailable",
             "private-profile.test": "private_profile", "suspended-profile.test": "account_suspended", "expired-brand.test": "domain_expired", "slow-shop.test": "timeout", "inside-redirect.test": "blocked_unsafe", "chennai-books.test": "ok"}
    q = call("POST", "cases/%s/captures" % c, {"urls": " ".join("http://%s/" % h for h in hosts), "purpose": "t"})
    ok("Diagram 9", "A capture waits for approval", all(call("GET", "captures/%d" % j)["status"] == "awaiting" for j in q["requested"]))
    for j in q["requested"]:
        call("POST", "captures/%d/approve" % j)
    done = until(lambda: (lambda l: l if all(j["status"] not in ("queued", "running") for j in l) else None)([call("GET", "captures/%d" % j) for j in r["requested"] + q["requested"]]), 900, 3)
    inner = [j for j in done if j["id"] in r["requested"]]
    ok("Capture safety", "Loopback, metadata and private addresses are never opened", inner and all(j["outcome"] == "blocked_unsafe" for j in inner), [(j["url"], j["outcome"]) for j in inner])
    by = {j["url"].split("/")[2]: j for j in done}
    for h, o in hosts.items():
        ok("Diagram 11 / (d)" if o != "ok" else "Diagram 9", "Recorded as " + o.replace("_", " "), by[h]["outcome"] == o, by[h]["outcome"])
    d = by["down-shop.test"]
    ok("Failed page", "Asked again, then an older copy is taken from the archive, one further back when the newest shows only the failure", len(d["attempts"]) == 2 and [x.get("time", "")[:10] for x in d["copies"]] == ["2026-08-01"] and len(d["copies"][0]["skipped"]) == 1, ([(a["outcome"], a.get("url")) for a in d["attempts"]], d["copies"]))
    ok("Failed page", "The older copy never takes the place of the capture", d["outcome"] == "page_unavailable" and d["record"]["http_status"] == 503 and all("archive-demo" not in (n["url"] or "") for n in d["record"]["navigation"]) and sha(call("GET", "captures/%d/older" % d["id"])) == d["copies"][0]["sha256"])
    ok("Failed page", "What the older copy shows is kept as a lead and marked", any(e["value"] == "downshop.old@okaxis" and "archived copy" in e["note"] for e in call("GET", "sources/%d" % d["source_id"])["entities"]), "not found")
    ok("Failed page", "A page behind a login or a bot check gives advice, not a login", by["members-forum.test"]["advice"] and len(by["members-forum.test"]["attempts"]) == 1 and by["bot-check.test"]["advice"])
    k = by["chennai-books.test"]
    a = next(j for j in done if "auto-check.test" in j["url"])
    ok("Bot check", "A check that opens by itself is waited for and recorded", a["record"].get("title") == "Auto Shop" and a["record"].get("bot_check", {}).get("passed") is True, a["record"].get("bot_check"))
    ok("Bot check", "A captured page is not opened again in a window", call("POST", "captures/%d/window" % k["id"]).get("HTTP") == 400)
    names = {f["name"]: f for f in k["files"]}
    rec = k["record"]
    ok("Diagram 10 / (d)", "Screenshot, visible text, page copy, requests and time are saved", {"screenshot.png", "text.txt", "page.mhtml", "capture.json", "requests.json"} <= set(names) and rec["accessed_utc"], list(names))
    png = call("GET", "captures/%d/file?name=screenshot.png" % k["id"])
    ok("Diagram 10 / (d)", "The screenshot SHA-256 is right", sha(png) == names["screenshot.png"]["sha256"] and png[:4] == b"\x89PNG")
    ok("Diagram 10 / (d)", "Final address, HTTP status and redirects are recorded", rec["final_url"] and rec["http_status"] == 200 and "redirect_count" in rec)
    ok("Capture safety", "The browser ran with its sandbox on", rec["browser_sandbox"])
    t = call("GET", "captures/%d/tree" % k["id"])
    page = next((f for f in t.get("files", []) if f["path"].endswith("index.html")), {})
    ok("Website copy", "Pages, styles and pictures form a tree of files", page and t["pages"] and any(f["kind"] == "screenshot" for f in t["files"]), t)
    z = call("GET", "captures/%d/website.zip" % k["id"])
    names = zipfile.ZipFile(io.BytesIO(z)).namelist() if isinstance(z, bytes) else []
    ok("Website copy", "The website is downloaded as one ZIP that opens with index.html", any(n.split("/")[-1] == "index.html" for n in names), names or z)
    ok("Website copy", "A path outside the copy is refused", call("GET", "captures/%d/tree?path=../../../app.db" % k["id"]).get("HTTP") in (400, 404))
    ok("Files", "Files and complaints of all cases are listed in one place", isinstance(call("GET", "files"), (list, dict)) and "rows" in call("GET", "complaints") and call("GET", "complaints?case=none")["rows"] == [])
    deep(c, data)
    return c


def deep(c, data):
    """Detailed capture, and the saved copy opened without network."""
    j = call("POST", "cases/%s/captures" % c, {"urls": "http://sbi-kyc-update.test/", "purpose": "t"})["requested"][0]
    call("POST", "captures/%d/approve" % j)
    k = until(lambda: (lambda x: x if x["status"] == "done" else None)(call("GET", "captures/%d" % j)), 300, 2)
    r, n = k["record"], {f["name"] for f in k["files"]}
    ok("Capture detail", "Contact, login and terms pages are saved; log-out and other websites are not opened", {p["label"] for p in r["linked_pages"] if p.get("file")} == {"Contact", "Login or sign-up", "Terms and policies"} and all(p["shot"] in n for p in r["linked_pages"]), r["linked_pages"])
    ok("Capture detail", "A different page for phones is noticed and saved", r["phone_view"]["different"] and {"pages/phone.png", "clone/phone.html.saved"} <= n, r.get("phone_view"))
    i = r["inside"]
    ok("Capture detail", "Hidden text, comment, analytics account, storage and script behaviour are recorded", i["hidden"] and i["comments"] and i["trackers"] == [{"service": "Google Tag Manager", "id": "GTM-PRACT1C"}] and "visitor" in i["local_storage"] and i["script_signs"], i)
    ok("Capture safety", "The app file is recorded but not downloaded", any(f["url"].endswith(".apk") for f in i["app_files"]) and not any("apk" in f for f in n), i["app_files"])
    ents = {e["value"] for t in ("email", "upi") for e in call("GET", "cases/%s/entities?type=%s" % (c, t))["rows"]}
    ok("Capture detail", "Identifiers on linked pages and the phone view are found", {"yono.kyc.desk@gmail.com", "yonodesk.refund@ybl"} <= ents, sorted(ents)[:30])
    v = call("POST", "captures/%d/site" % j)
    root = B.replace("/api/", "/")
    got = lambda a: urllib.request.urlopen(root + a, timeout=20)
    m = got(v["address"])
    rules, text = m.headers["Content-Security-Policy"], m.read().decode()
    ok("Offline copy", "The saved website opens itself, and its rules let nothing out", "default-src 'none'" in rules and "sandbox allow-scripts;" in rules and "http" not in rules and "form-action 'none'" in rules, rules)
    ok("Offline copy", "Only the app's own small script is in the page", len(re.findall(r"<script", text)) == 1 and not re.search(r"""(?:src|href|action)\s*=\s*["']?https?:""", text), text[:200])
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(Path(__file__).resolve().parents[1] / ".venv" / "browsers"))
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        g = b.new_page(viewport={"width": 1300, "height": 800})
        asked = []
        g.on("request", lambda q: asked.append(q.url))
        g.goto(root)
        g.click(".practice button >> nth=0")
        g.wait_for_selector("#me")
        g.evaluate("job => { openLocal(job, 'x'); }", j)
        f = g.frame_locator("dialog.whole iframe")
        f.locator("body").wait_for()
        z = g.evaluate("(() => { const r = document.querySelector('dialog.whole iframe').getBoundingClientRect(); return [r.x, r.y, r.width - innerWidth, r.height - innerHeight, document.querySelectorAll('dialog.whole button').length]; })()")
        ok("Offline copy", "The website fills the screen with one button only", z == [0, 0, 0, 0, 1], z)
        f.locator("a", has_text="Contact").first.click()
        g.wait_for_timeout(1000)
        ok("Offline copy", "A link leads to the saved page", "contact" in g.frames[-1].url.lower(), g.frames[-1].url)
        for a in ("http://127.0.0.1:%d/" % (PORT + 1), "https://example.org/"):
            g.evaluate("a => { document.querySelector('dialog.whole iframe').src = a; }", a)
            g.wait_for_timeout(300)
        ok("Offline copy", "Nothing was asked from another server", all(a.startswith((root, "data:", "blob:")) for a in asked), [a for a in asked if not a.startswith((root, "data:", "blob:"))])
        g.click(".wholex")
        g.wait_for_timeout(800)
        ok("Offline copy", "The X closes it", g.locator("dialog.whole").count() == 0)
        b.close()
    call("POST", "sites-open/%s/close" % v["token"], {}, "analyst")
    ok("Offline copy", "Another user cannot close it", got(v["address"]).status == 200)
    call("POST", "sites-open/%s/close" % v["token"], {})
    try:
        got(v["address"])
        gone = False
    except urllib.error.HTTPError as e:
        gone = e.code == 404
    ok("Offline copy", "After closing its address is dead", gone)


def automation(data):
    st = call("GET", "status")
    names = [k for k, _ in st["stages"] + st["outputs"]]
    call("POST", "demo", {"kind": "lists"})  # the practice blacklist
    opt = {**{k: True for k in names}, "mode": "rules", "hours": 12, "watch": ["ip", "dns", "hosting", "registrar", "ssl", "content", "payid"]}
    r = call("PUT", "automate/file?name=ncrp_daily.xlsx&options=" + urllib.request.quote(json.dumps(opt)), raw=(S / "ncrp_daily_2026-12-22.xlsx").read_bytes(), who="analyst")
    ok("Automate all", "One press: file upload starts a full run", "batch" in r, r)
    c, run = r["case"], finish(r["batch"])[0]
    ok("Automate all", "Every ticked step finished", run["status"] == "done" and all(s["state"] == "ok" for s in run["steps"]), [(s["key"], s["state"], s["detail"]) for s in run["steps"] if s["state"] != "ok"] or run["status"])
    comps = call("GET", "cases/%s/complaints" % c)
    ok("(a)", "12 NCRP complaints read with number, date, category, narrative", len(comps) == 12 and all(x["ref"] and x["date"] and x["category"] and x["narrative"] for x in comps), len(comps))
    ents = [e for x in comps for e in call("GET", "complaints/%d" % x["id"])["entities"]]
    need = {("domain", "lotus-trade-vip.test"), ("domain", "sbi-kyc-update.test"), ("upi", "easytask.hr@okicici"), ("phone", "+919000067890"), ("bank_account", "50100999888777"), ("social", "instagram:festive.megasale"), ("social", "telegram:practice_lotus_vip_demo")}
    ok("(b)", "URLs, domains, Instagram, Telegram, phone, UPI and bank accounts extracted, also from 'dot' and hxxp spelling", need <= {(e["type"], e["value"]) for e in ents}, need - {(e["type"], e["value"]) for e in ents})
    ok("(b)", "The complainant's own number and account are marked as such", {"+919840011223", "50100111222333"} <= {e["value"] for e in ents if e["role"] == "complainant"})
    sites = {s["url"]: s for s in call("GET", "cases/%s/sites" % c)["sites"]}
    full = {u: call("GET", "sites/%d" % s["id"]) for u, s in sites.items()}
    g = lambda h: full["http://" + h]
    P = lambda h: g(h)["profile"]
    hit = lambda h: {f["id"] for f in P(h)["flags"] if f["state"] == "hit"}
    ok("(c)", "Statuses New, Blacklisted, Previously Reported and Whitelisted are assigned", [P(h)["intel"]["status"] for h in ("festive-megasale.test", "lucky-bet777.test", "quick-loan-desk.test", "chennai-books.test")] == ["New", "Blacklisted", "Previously Reported", "Whitelisted or Benign"], [s["status"] for s in sites.values()])
    ok("(c)", "Look-alike of a known domain and of a brand found", any(a["of"] == "lotus-trades.test" for a in P("lotus-trade.test")["intel"]["lookalikes"]) and P("sbi-kyc-update.test")["intel"]["lookalikes"], P("lotus-trade.test")["intel"]["lookalikes"])
    i = P("sbi-kyc-update.test")["domain_info"]
    ok("(e)", "Registrar, dates, status, abuse contact, DNS, IP, host, ASN and TLS recorded (practice data)", i["registration"]["registrar"] and i["registration"]["created"] and i["registration"]["abuse_email"] and i["dns"]["NS"] and i["ips"][0]["asn"] and "tls" in i)
    b = P("lucky-bet777.test")["intel"]
    ok("(f)", "Blacklist result keeps source, date, reason, reliability and past action", b["blacklist"] == "Confirmed Blacklisted" and all(b["blacklist_hits"][0].get(k) for k in ("source", "date", "reason", "reliability", "action")), b["blacklist_hits"])
    want = {"sbi-kyc-update.test": "phishing", "incometax-refund-desk.test": "phishing", "lotus-trade.test": "fake_invest", "festive-megasale.test": "fake_shop", "quick-loan-desk.test": "fake_loan", "easytask-jobs.test": "fake_job", "lucky-bet777.test": "gambling", "chennai-books.test": "benign"}
    got = {h: P(h)["classification"]["type"] for h in want}
    ok("(k)", "The eight practice types are recommended as designed", all(got[h] == t or h.startswith("incometax") and got[h] in ("phishing", "fake_gov") for h, t in want.items()), got)
    p = P("festive-megasale.test")["payment"]
    ok("(g)", "UPI, UPI QR, card and gateway recognised", {"UPI", "UPI QR", "Debit/Credit Card", "Payment gateway"} <= set(p["modes"]), p["modes"])
    ok("(g)", "Gateway mismatch, foreign payment page, several UPI IDs and unnamed QR receiver flagged", {"p_gateway_mismatch", "p_other_domain", "p_multiple", "p_qr"} <= hit("festive-megasale.test"), hit("festive-megasale.test"))
    ok("(g)", "Cryptocurrency-only and gift-card payment flagged", "p_crypto" in hit("lotus-trade.test") and "p_giftcard" in hit("easytask-jobs.test"))
    ok("(n)", "The QR image is cut out, hashed and decoded", p["qr"] and p["qr"][0]["upi"] == "rkstores2291@okaxis" and sha(call("GET", "sites/%d/qr?name=%s" % (g("festive-megasale.test")["id"], p["qr"][0]["image"]))) == p["qr"][0]["sha256"], p["qr"])
    ok("(h)", "Payment score 0-100 with a reason for every flag", 0 < p["score"]["percent"] <= 100 and all(f["reason"] for f in P("festive-megasale.test")["flags"]))
    groups = {f["group"] for h in want for f in P(h)["flags"] if f["state"] == "hit"}
    ok("(i)", "Red flags in all four groups", groups == {"domain", "content", "payment", "intelligence"}, groups)
    s = P("sbi-kyc-update.test")["score"]
    fl = P("sbi-kyc-update.test")["flags"]
    k = call("GET", "rules")["rules"]
    fam, got_p = {}, 0
    for f in sorted((f for f in fl if f["state"] == "hit"), key=lambda f: (-f["weight"] * f["confidence"] * f["severity"], f["id"])):
        key = next(x for x in k["flags"] if x["id"] == f["id"]).get("family") or f["id"]
        got_p += f["weight"] * f["confidence"] * f["severity"] / 1e4 * (k["scoring"]["repeat"] / 100) ** fam.get(key, 0)
        fam[key] = fam.get(key, 0) + 1
    n, m = sum(f["state"] == "hit" for f in fl), sum(f["state"] != "na" for f in fl)
    ok("(j)", "Red flags, applicable criteria, percentage, weighted score and level agree when recalculated here", (s["flags"], s["applicable"], s["flag_percent"], s["percent"]) == (n, m, round(100 * n / m), round(100 * (1 - 2.718281828 ** (-got_p / k["scoring"]["scale"])))) and s["level"] == max((x for x in k["levels"] if s["percent"] >= x["from"]), key=lambda x: x["from"])["name"], (s, n, m, got_p))
    t = json.loads(json.dumps({x: v for x, v in k.items() if x != "id"}))
    t["scoring"]["method"] = "share"
    tried = call("POST", "rules/try", t)
    ok("(j)", "Another scoring method can be tried on all websites without saving", tried.get("sites", 0) >= 8 and tried["changed"] and call("GET", "rules")["rules"]["id"] == k["id"], tried)
    t["scoring"]["scale"] = 0
    ok("(j)", "A scoring setting that cannot work is refused", call("POST", "rules/try", t).get("HTTP") == 400)
    ok("(g)", "Every payment mode says where it was seen", set(p["modes"]) == set(p["proof"]), (p["modes"], p["proof"]))
    ok("(j)", "A genuine shop is not tied to fraud by a common DNS provider", not hit("chennai-books.test") & {"i_malicious", "i_blacklisted", "d_shared_infra"} and sites["http://chennai-books.test"]["score"]["level"] == "Low", hit("chennai-books.test"))
    ok("(j)", "A page nobody could view is never recommended for blocking or notice", all(x["profile"]["action"] not in ("Block", "Notice") for x in full.values() if x["profile"]["capture"]["outcome"] in ("dns_failure", "timeout", "page_unavailable")))
    rel = {o["domain"]: {l["relation"] for l in o["links"]} for o in P("lotus-trade.test")["infrastructure"]["related"]}
    ok("(m)", "Two investment sites joined by certificate, wallet, contact and text", {"Same TLS certificate", "Same payment identifier", "Same contact", "Similar page text"} <= rel.get("lotus-trade-vip.test", set()), rel)
    gr = [{d["domain"] for d in q["domains"]} for q in call("GET", "cases/%s/sites" % c)["clusters"]]
    ok("(m)", "The two investment sites are grouped; the genuine shop is in no group", any({"lotus-trade.test", "lotus-trade-vip.test"} <= q for q in gr) and not any("chennai-books.test" in q for q in gr), gr)
    ok("(m)", "A shared IP address alone does not put a website into a group", not any("quick-loan-desk.test" in q for q in gr) and max(map(len, gr)) < 9, gr)
    ok("(n)", "The beneficiary name is read without the words after it", P("quick-loan-desk.test")["payment"]["beneficiaries"] == ["Suresh Demo"], P("quick-loan-desk.test")["payment"]["beneficiaries"])
    ok("(d)", "A redirecting link is followed and its target recorded", P("offer-link.test")["final_url"].startswith("http://festive-megasale.test"), P("offer-link.test")["final_url"])
    net = [json.loads(p.read_text()) for p in (data / "cases" / c / "captures").rglob("requests.json")]
    meth = {x.get("method") for n in net for x in (n if isinstance(n, list) else n.get("requests", []))}
    ok("Conditions", "Passive: the captured pages received only GET requests", meth == {"GET"}, meth)
    out = {"ZIP" if f["name"].endswith(".zip") else f["name"].rsplit("_", 1)[1]: f for f in run["outputs"]}
    files = {k: call("GET", "runs/%d/file?name=%s" % (run["id"], f["name"])) for k, f in out.items()}
    ok("Three outputs", "ZIP, PDF and TXT (also XLSX, CSV) are written", {"ZIP", "report.pdf", "results.txt", "table.xlsx", "table.csv"} == set(files) and files["report.pdf"][:4] == b"%PDF", list(files))
    ok("Secure hash", "Each downloaded file matches its SHA-256", all(sha(files[k]) == out[k]["sha256"] for k in out))
    sums, sig, pub = [call("GET", "runs/%d/file?name=%s" % (run["id"], n)) for n in ("SHA256SUMS.txt", "SHA256SUMS.txt.sig", "signing.pub")]
    ok("Secure hash", "The hash list signature is valid, a changed list is not", signed(sums, sig, pub) and not signed(sums + b"x", sig, pub))
    z = zipfile.ZipFile(io.BytesIO(files["ZIP"]))
    ok("One ZIP", "The run ends with one ZIP named after the case and the date, the single files lie apart", re.fullmatch(r"CASE-[0-9A-F]+_\d{4}-\d\d-\d\d\.zip", out["ZIP"]["name"]) and [p.name for p in (data / "cases" / c / "outputs").glob("*/*.zip")] == [out["ZIP"]["name"]] and not list((data / "cases" / c / "outputs").glob("*/*.pdf")), out["ZIP"]["name"])
    root = z.namelist()[0].split("/")[0] + "/"
    root = root if all(n.startswith(root) for n in z.namelist()) else ""
    zs = z.read(root + "SHA256SUMS.txt")
    listed = dict(reversed(l.split("  ", 1)) for l in zs.decode().splitlines())
    inside = {n[len(root):] for n in z.namelist() if not n.endswith("/")}
    ok("Secure hash", "Every file in the ZIP is listed and matches", all(sha(z.read(root + n)) == h for n, h in listed.items()) and inside - set(listed) <= {"SHA256SUMS.txt", "SHA256SUMS.txt.sig", "signing.pub"} and signed(zs, z.read(root + "SHA256SUMS.txt.sig"), z.read(root + "signing.pub")), inside - set(listed))
    ok("Three outputs", "The ZIP holds screenshots, captures, sources, results, log, PDF and TXT", all(any(k in n for n in inside) for k in ("screenshots/", "captures/", "sources/", "results/", "logs/", ".pdf", ".txt")) and sum(n.startswith("screenshots/") for n in inside) >= 10)
    txt = files["results.txt"].decode("utf-8")
    fields = ["Complaint ID", "URL", "Final URL", "Domain", "Website Type", "Fraud Type", "Blacklist Status", "Blacklist Source", "Domain Age", "Hosting/IP", "Payment Mode", "Payment Gateway", "Anonymous Transfer", "Suspicious Payment Indicator", "Payment Red Flags", "Website Red Flags", "Red-Flag Percentage", "Risk Level", "AI Confidence", "Evidence Available", "Human Verification", "Reviewer Remarks", "Action Recommended", "Date/Time"]
    ok("Expected Outputs", "All 24 fields for each of the %d websites in the TXT" % len(sites), all(len(re.findall(r"^%s:" % re.escape(f), txt, re.M)) == len(sites) for f in fields), [f for f in fields if len(re.findall(r"^%s:" % re.escape(f), txt, re.M)) != len(sites)])
    from openpyxl import load_workbook
    rows = list(csv.reader(io.StringIO(files["table.csv"].decode("utf-8-sig"))))
    ok("(p)", "CSV and Excel exports open and hold all rows", len(rows) == len(sites) + 1 and load_workbook(io.BytesIO(files["table.xlsx"])).worksheets[0].max_row > len(sites))
    v = call("POST", "runs/%d/verify" % run["id"])
    ok("Secure hash", "Verify reports unchanged files", v["signature"] and all(f["ok"] for f in v["files"]), v)
    p = next((data / "cases" / c / "outputs").glob("*/single_files/*results.txt"))
    keep = p.read_bytes()
    os.chmod(p, 0o600)
    p.write_bytes(keep.replace(b"High", b"Low ", 1))
    v = call("POST", "runs/%d/verify" % run["id"])
    ok("Secure hash", "Changing one word in the TXT is detected", any(f["state"] == "Changed" for f in v["files"]), v)
    p.write_bytes(keep)
    return c, sites, full


def people(data, c, sites, full):
    x = full["http://sbi-kyc-update.test"]
    n = "sites/%d/" % x["id"]
    good = {"approved": True, "fingerprint": x["fingerprint"], "flags": [f["id"] for f in x["profile"]["flags"] if f["state"] == "hit"][1:], "formats": ["pdf", "docx", "txt", "zip"], "to": "Practice host, abuse@hosting.example", "officer": {"name": "Practice Officer", "rank": "DIG (practice)", "office": "Practice office", "order": "PRACTICE-1", "email": "practice@example.invalid"}}
    bad = [call("POST", n + "notice", {**good, **q}, "analyst").get("HTTP") for q in ({"approved": False}, {"flags": []}, {"formats": []}, {"officer": {}}, {"to": "[to be completed]"}, {"fingerprint": "old"})]
    ok("(o)", "No notice without approval, checked flags, officer, recipient and format", bad == [400] * 6 and not call("GET", n[:-1])["notices"], bad)
    q = {z["url"]: z["flag"]["state"] for z in call("GET", "flagged")}
    ok("Flagged list", "The run moved dangerous websites to the list and left the genuine shop out", q.get("http://sbi-kyc-update.test") == "waiting" and "http://chennai-books.test" not in q, q)
    r = call("POST", n + "review", {"decision": "reject", "fingerprint": x["fingerprint"]}, "analyst")
    ok("(l)", "Rejecting needs remarks", r.get("HTTP") == 400, r)
    hits = [f["id"] for f in x["profile"]["flags"] if f["state"] == "hit"]
    call("POST", n + "review", {"decision": "accept", "fingerprint": x["fingerprint"], "remarks": "Checked against the screenshot", "evidence": "Screenshot", "flags": {h: "confirmed" for h in hits[1:]} | {hits[0]: "rejected"}}, "analyst")
    y = call("GET", n[:-1])
    ok("(l)", "Accept, remarks, evidence and each flag are recorded with the reviewer", y["verified"]["state"] == "Confirmed" and y["reviews"][0]["who"] == "analyst" and y["verified"]["review"]["flags"][hits[0]] == "rejected", y["reviews"])
    kn, fam, want = call("GET", "rules")["rules"], {}, 0
    for f in sorted((f for f in x["profile"]["flags"] if f["id"] in hits[1:]), key=lambda f: (-f["weight"] * f["severity"], f["id"])):
        key = next(z for z in kn["flags"] if z["id"] == f["id"]).get("family") or f["id"]
        want += f["weight"] * f["severity"] / 100 * (kn["scoring"]["repeat"] / 100) ** fam.get(key, 0)
        fam[key] = fam.get(key, 0) + 1
    ok("(l)", "A rejected flag leaves the score, confirmed ones count in full", abs(y["verified"]["score"]["points"] - want) < .06 and hits[0] not in y["verified"]["score"]["adds"] and y["verified"]["score"]["confidence"] == 100, (want, y["verified"]["score"]))
    r = call("POST", n + "notice", good, "analyst")
    y = call("GET", n[:-1])
    docs = {f["name"].rsplit(".", 1)[1]: call("GET", n + "notice?name=" + f["name"]) for f in y["notices"]}
    ok("(o)", "After approval the notice is written as PDF, DOCX, TXT and ZIP", set(docs) == {"docx", "pdf", "txt", "zip"} and docs["pdf"][:4] == b"%PDF" and y["flag"]["state"] == "approved", r)
    if "docx" in docs:
        from docx import Document
        d = Document(io.BytesIO(docs["docx"]))
        t = "\n".join([p.text for p in d.paragraphs] + [q.text for tb in d.tables for rw in tb.rows for q in rw.cells])
        ok("(o)", "The final notice names the law, the exact URL and the officer and has no open fields", all(k in t for k in ("PRACTICE DATA", "79(3)(b)", "http://sbi-kyc-update.test", "Practice Officer")) and "[" not in t and "DRAFT" not in t, t[:300])
    z = "sites/%d/" % full["http://lotus-trade.test"]["id"]
    call("POST", z + "decline", {"reason": "test"}, "analyst")
    ok("Flagged list", "Declining writes no notice", call("GET", z[:-1])["flag"]["state"] == "declined" and not call("GET", z[:-1])["notices"])
    for h, dec, extra, want in (("lucky-bet777.test", "modify", {"website_type": "illegal", "fraud_type": "gambling"}, "Confirmed"), ("easytask-jobs.test", "further", {}, "Pending"), ("lotus-trade-vip.test", "reject", {}, "Rejected"), ("chennai-books.test", "benign", {}, "Rejected")):
        z = full["http://" + h]
        r = call("POST", "sites/%d/review" % z["id"], {"decision": dec, "fingerprint": z["fingerprint"], "remarks": "Test of " + dec, **extra}, "analyst")
        ok("(l)", "Decision '%s' gives %s" % (dec, want), call("GET", "sites/%d" % z["id"])["verified"]["state"] == want, r)
    comp = next(q for q in call("GET", "cases/%s/complaints" % c) if "festive" in q["narrative"])
    names = [k for k, _ in call("GET", "status")["stages"] + call("GET", "status")["outputs"]]
    r = finish(call("POST", "automate", {"targets": [{"case": c, "complaint": comp["id"]}], "options": {**{k: True for k in names}, "live": True, "reuse": False}}, "analyst")["batch"])[0]
    quiet = call("GET", "runs/%d/live" % min(x["id"] for x in call("GET", "runs?case=" + c)))
    ok("Live view", "A run over a whole file works quietly by itself", quiet["events"] == [], quiet["events"][:3])
    ev = call("GET", "runs/%d/live" % r["id"])["events"]
    shots = [e for e in ev if e.get("pic")]
    ok("Live view", "The run of one complaint shows each step, the HTTP answer and the screenshots", {"step", "http", "picture", "check", "risk"} <= {e["stage"] for e in ev} and any("HTTP 200" in e["text"] for e in ev) and shots, [(e["stage"], e["text"]) for e in ev][:60])
    ok("Live view", "Each picture is the one the browser hashed", all(sha(call("GET", "runs/%d/live/%s" % (r["id"], e["sha256"]))) == e["sha256"] for e in shots) and call("GET", "runs/%d/live/%s" % (r["id"], "0" * 64)).get("HTTP") == 404)
    ok("Per complaint", "One complaint can be run alone, with its own ZIP, PDF and TXT", r["status"] in ("done", "warnings") and len(r["outputs"]) == 5 and r["ref"] == comp["ref"], r["steps"])
    z = zipfile.ZipFile(io.BytesIO(call("GET", "runs/%d/file?name=%s" % (r["id"], next(f["name"] for f in r["outputs"] if f["name"].endswith(".zip"))))))
    blob = b"".join(z.read(q) for q in z.namelist() if q.endswith((".txt", ".json", ".jsonl", ".csv")))
    ok("Per complaint", "Its ZIP does not contain another complainant's phone number or account", b"9840011223" not in blob and b"50100111222333" not in blob)
    r = finish(call("POST", "automate", {"targets": [{"case": c}], "options": {"txt": True, "extract": True}}, "analyst")["batch"])[0]
    ok("Checkboxes", "Only ticked steps run and only ticked files are written", {s["key"] for s in r["steps"] if s["state"] == "ok"} == {"extract", "outputs"} and [f["name"][-4:] for f in r["outputs"]] == [".txt"], r["steps"])
    ok("Checkboxes", "Nothing ticked is refused", call("POST", "automate", {"targets": [{"case": c}], "options": {}}).get("HTTP") == 400)
    a = call("POST", "automate", {"targets": [{"case": c}], "options": {"capture": True, "extract": True, "txt": True, "reuse": False}}, "analyst")
    time.sleep(2)
    call("POST", "runs/%d/cancel" % a["runs"][0], {}, "analyst")
    ok("Automate all", "A run can be cancelled", finish(a["batch"])[0]["status"] == "cancelled")


def watching(data, c, full):
    lst = lambda: {w["url"]: w for w in call("GET", "monitor")["list"]}
    one = lambda u: call("GET", "monitor/%d" % lst()[u]["id"])
    checked = lambda u, old=None: until(lambda: (lambda w: w if w["last_check"] and w["last_check"] != old else None)(one(u)), 300)
    lotus, sale, sbi = "http://lotus-trade.test", "http://festive-megasale.test", "http://sbi-kyc-update.test"
    w = lst()
    ok("Monitoring", "The whole-case run put its websites on the monitoring list and started them", lotus in w and w[lotus]["hours"] == 12 and all(x["state"] == "Started" for x in w.values()), w)
    ok("Monitoring", "The harmless website was left out", "http://chennai-books.test" not in w, list(w))
    ok("Monitoring", "Only the ticked items are monitored", set(w[lotus]["items"]) == {"ip", "dns", "hosting", "registrar", "ssl", "content", "payid"}, w[lotus]["items"])
    ok("Monitoring", "An address is listed once", call("POST", "monitor", {"sites": [w[lotus]["site_id"]], "items": ["ip"], "hours": 5}, "analyst")["already"] == [w[lotus]["id"]] and lst()[lotus]["hours"] == 12)
    ok("Monitoring", "Nothing ticked, a wrong interval and a viewer are refused", call("POST", "monitor/%d/settings" % w[lotus]["id"], {"items": [], "hours": 5})["HTTP"] == 400 and call("POST", "monitor/%d/settings" % w[lotus]["id"], {"items": ["ip"], "hours": 0})["HTTP"] == 400 and call("POST", "monitor/stop", {"ids": None}, "viewer")["HTTP"] == 403)
    for u in (lotus, sale, sbi):
        checked(u)
    call("POST", "monitor/%d/settings" % w[sbi]["id"], {"items": ["registrar"], "hours": 7}, "analyst")
    ok("Monitoring", "Settings are kept per website", lst()[sbi]["items"] == ["registrar"] and lst()[sbi]["hours"] == 7 and lst()[lotus]["hours"] == 12)
    was = one(sale)["last_check"]
    time.sleep(1.1)
    call("POST", "monitor/%d/settings" % w[sale]["id"], {"items": ["status"], "hours": 12}, "analyst")
    checked(sale, was)

    # Stop in the middle of a check
    others = [x["id"] for x in lst().values() if x["url"] != lotus]
    r = call("POST", "monitor/stop", {"ids": others}, "analyst")
    ok("Monitoring", "Stop is confirmed for every chosen website", sorted(r["done"]) == sorted(others) and not r["failed"] and all(x["state"] == "Stopped" and not x["next_check"] for x in lst().values() if x["id"] in others), r)
    before = one(lotus)
    call("POST", "monitor/%d/check" % w[lotus]["id"])
    time.sleep(2.5)
    r = call("POST", "monitor/stop", {"ids": [w[lotus]["id"]]}, "analyst")
    ps = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True).stdout if shutil.which("ps") else ""
    ok("Monitoring", "Stop ends a check that is running; no page process is left", r["done"] and "app.workers.capture" not in ps, (r, [x for x in ps.splitlines() if "workers" in x]))
    time.sleep(8)
    after = one(lotus)
    ok("Monitoring", "A stopped website is not checked again", after["state"] == "Stopped" and after["last_check"] == before["last_check"] and not after["next_check"], after["last_check"])
    ok("Monitoring", "A stopped website refuses Check now", call("POST", "monitor/%d/check" % w[lotus]["id"]).get("HTTP") == 400)

    # Changes
    prof = lambda: call("GET", "sites/%d" % full[lotus]["id"])
    p0 = prof()
    call("POST", "demo/change")
    try:
        r = call("POST", "monitor/start", {"ids": [w[lotus]["id"], w[sale]["id"]]}, "analyst")
        ok("Monitoring", "Start is confirmed", len(r["done"]) == 2 and lst()[lotus]["state"] == lst()[sale]["state"] == "Started", r)
        checked(lotus, before["last_check"])
        x = until(lambda: (lambda q: q if q["alerts"] else None)(one(sale)), 200) or one(sale)
        ok("(p)", "Alert when a website goes offline", [a["kind"] for a in x["alerts"]] == ["Availability changed"], x["alerts"])
        x = until(lambda: (lambda q: q if q["alerts"] and q["alerts"][0]["detail"].get("capture") else None)(one(lotus)), 120) or one(lotus)
        kinds = {a["kind"] for a in x["alerts"]}
        need = {"IP address changed", "Hosting changed", "Registrar changed", "SSL certificate changed", "Website content changed", "Payment identifier changed"}
        ok("(p)", "Alerts for IP, hosting, registrar, certificate, content and payment changes", need <= kinds, need - kinds)
        a = next((a for a in x["alerts"] if a["kind"] == "Payment identifier changed"), {"detail": {}, "old": "", "new": ""})
        ok("(p)", "An alert holds before, after, IP and the saved page", a["old"] and a["new"] and a["old"] != a["new"] and a["detail"].get("ips") and a["detail"].get("screenshot_sha256"), a)
        j = call("GET", "captures/%s" % a["detail"].get("capture"))
        ok("(p)", "The page that shows the change is stored as hashed evidence", "HTTP" not in j and j.get("outcome") in ("ok", "partial"), str(j)[:200])
        ok("Monitoring", "Monitoring does not touch the analysis or the decision", prof()["profile"] == p0["profile"] and prof()["verified"] == p0["verified"])
        ok("(p)", "A change of an item that is not ticked gives no alert", "Payment gateway changed" not in kinds and not any(a["kind"] != "Availability changed" for a in one(sale)["alerts"]), kinds)
        n = len(x["alerts"])
        call("POST", "monitor/%d/check" % w[lotus]["id"])
        checked(lotus, x["last_check"])
        ok("(p)", "The same change is not reported twice", len(one(lotus)["alerts"]) == n, len(one(lotus)["alerts"]))
    finally:
        call("POST", "demo/change")
    rd = lambda: list(csv.reader(io.StringIO(call("GET", "monitor/export.csv?id=%d" % w[lotus]["id"]).decode("utf-8-sig"))))
    long = rd()
    ok("(p)", "The full export holds time, IP, hosting, SSL and hashes for each change", {"Time", "Before", "After", "IP address", "Hosting", "Registrar", "SSL SHA-256", "Screenshot SHA-256", "Time (UTC)"} <= set(long[0]) and all(r[long[0].index("IP address")] and r[0] for r in long[1:]) and len(long) == n + 2, long[:3])
    call("POST", "monitor/options", {"full": False})
    ok("(p)", "The setting gives a short export", len(rd()[0]) == 7, rd()[0])
    call("POST", "monitor/options", {"full": True})
    ok("(p)", "Changes export as Excel", call("GET", "monitor/export.xlsx")[:2] == b"PK")

    # No false alarm when this computer is offline; no doubled alarm for flapping (tested on the function itself)
    code = """
import json, sys
from app import store, monitor
cur = lambda **k: {**dict(ip=['1.1.1.1'], content='a b c d e f g h i j k l 10:22', status='Online'), **k}
c = monitor.compare
print(json.dumps([c(cur(), cur()), [x[0] for x in c(cur(), cur(ip=['2.2.2.2']))], c(cur(), cur(ip=None)), c(cur(), cur(content='a b c d e f g h i j k l 11:59')), c({'expiry': {'SSL certificate': '2000-01-01', '_': '2999-01-01'}, '_warned': {'SSL certificate': ['2000-01-01', 1]}}, {'expiry': {'SSL certificate': '2000-01-01'}})]))
"""
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT, env={**os.environ, "PATROL_DATA": str(data)})
    ok("Monitoring", "Failed lookups, clocks and repeated expiry warnings raise no alert", out.stdout and json.loads(out.stdout) == [[], ["ip"], [], [], []], out.stdout + out.stderr[-300:])
    code = "from app import monitor as m; l = lambda r, s: {'relation': r, 'strength': s}; print(m.close([l('Same IP address', 'medium'), l('Same nameserver', 'weak')]), m.close([l('Same payment identifier', 'strong')]), m.close([l('Linked by redirect or page reference', 'medium')]))"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT, env={**os.environ, "PATROL_DATA": str(data)}).stdout.split()
    ok("Monitoring", "Shared hosting alone is not reported as a related domain", out == ["False", "True", "True"], out)
    ok("Monitoring", "Stop all is confirmed", not call("POST", "monitor/stop", {"ids": None})["failed"] and all(x["state"] == "Stopped" for x in lst().values()))
    call("POST", "monitor/start", {"ids": [w[lotus]["id"]]})
    call("POST", "monitor/%d/remove" % w[sale]["id"], {}, "analyst")
    ok("Monitoring", "A website can be taken off the list", sale not in lst() and call("GET", "monitor/%d" % w[sale]["id"]).get("HTTP") == 404)

    # Result boxes and the question after a single complaint
    m = next(x for x in call("GET", "cases/%s/complaints" % c) if "festive" in x["narrative"])
    q = finish(call("POST", "automate", {"targets": [{"case": c, "complaint": m["id"]}], "options": {**{k: True for k, _ in call("GET", "status")["stages"]}, "txt": True, "watch": ["status"], "hours": 3}}, "analyst")["batch"])[0]
    b = call("GET", "runs/%d/results" % q["id"])["sites"]
    ok("Result boxes", "The results of a run are served as boxes with all 24 fields", b and all(len(x["record"]) == 24 and x["score"] and x["ip"] for x in b), str(b)[:300])
    ok("Monitoring", "After a single complaint nothing is added without asking", sale not in lst() and all(x["watch"] is None for x in b if x["url"] == sale), list(lst()))
    call("POST", "monitor", {"sites": [x["id"] for x in b if x["url"] == sale], "items": ["status"], "hours": 24}, "analyst")
    ok("Monitoring", "Saying yes adds and starts it", lst().get(sale, {}).get("state") == "Started")


def connections(data, c, full):
    """Linked databases, reference websites and the Infrastructure view."""
    p = str(ROOT / "demo" / "samples" / "previous_records.db")
    t = call("POST", "dblinks/test", {"kind": "sqlite", "path": p})
    ok("Connections", "Testing a connection gives every table with its row count", t.get("ok") and {x["name"]: x["rows"] for x in t["tables"]} == {"officers": 0, "old_complaints": 5}, t)
    bad = [call("POST", "dblinks/test", b) for b in ({"kind": "sqlite", "path": "/none.db"}, {"kind": "mysql", "host": "127.0.0.1", "port": "9", "database": "x"}, {"kind": "postgresql", "host": "127.0.0.1", "port": "abc", "database": "x"}, {"kind": "mongodb", "host": "127.0.0.1", "port": "9", "database": "x"}, {"kind": "mssql", "host": "127.0.0.1", "port": "9", "database": "x"}, {"kind": "oracle", "host": "127.0.0.1", "port": "9", "database": "x"}, {"kind": "mysql", "host": "127.0.0.1"})]
    ok("Connections", "A failed connection gives the reason and a one-line solution, for every database type", all(b.get("ok") is False and b["error"] and b["fix"] and "\n" not in b["fix"] for b in bad), bad)
    ok("Connections", "A server of another type is recognised as such", "does not behave" in call("POST", "dblinks/test", {"kind": "postgresql", "host": "127.0.0.1", "port": "8791", "database": "x"}).get("error", ""))
    cols = {x["name"]: x["use"] for x in call("POST", "dblinks/columns", {"kind": "sqlite", "path": p, "table": "old_complaints"})["columns"]}
    ok("Connections", "The meaning of the columns is suggested and names of victims are left out", [cols[k] for k in ("website", "server_ip", "name_servers", "upi_id", "suspect_mobile", "record_no", "narrative", "victim_name")] == ["url", "ip", "nameserver", "upi", "phone", "ref", "mixed", "ignore"], cols)
    i = call("POST", "dblinks", {"kind": "sqlite", "path": p, "name": "Old records", "table": "old_complaints", "cols": cols, "password": "never-shown-7", "remember": True})["id"]
    until(lambda: call("GET", "connect")["links"][0]["state"] in ("ok", "error"), 30)
    d = call("GET", "connect")
    ok("Connections", "The linked table is read and its password is never sent back", d["links"][0]["records"] == 5 and "never-shown-7" not in json.dumps(d), d["links"])
    x = call("GET", "cases/%s/infra" % c)
    g = {k["key"]: k["rows"] for k in x["groups"]}
    ok("Infrastructure", "Earlier records are linked through UPI ID, IP address, nameserver, phone and wallet", {s["type"] for r in x["records"] for s in r["same"]} >= {"UPI ID", "IP address", "nameserver", "phone", "wallet"} and "Practice Person" not in json.dumps(x), x["records"][:2])
    ok("Infrastructure", "A domain known only from an earlier record appears as related and in a cluster", any(r["other"] == "sbi-kyc-verify.test" and r["strength"] == "strong" for r in g["related"]) and any("sbi-kyc-verify.test" in [y["domain"] for y in k["domains"]] for k in g["clusters"]))
    ok("Infrastructure", "Hosting, history, nameserver, payment, registration and reference groups are filled", all(g[k] for k in ("hosting", "history", "ns", "pay", "reg", "link")), {k: len(v) for k, v in g.items()})
    ok("Infrastructure", "One shared nameserver alone stays a weak connection", all(r["strength"] == "weak" for r in g["related"] if len(r["reasons"]) == 1 and r["reasons"][0].startswith("Same nameserver")))
    ok("Connections", "The websites that need no key are on at first, the others are off", all(s["enabled"] == (s["key"] != "needed") for s in d["sites"]) and len(d["sites"]) == 34, [(s["id"], s["enabled"], s.get("key")) for s in d["sites"]])
    r = call("POST", "refs/virustotal/on", {})
    ok("Connections", "A website that needs a key is not switched on without one, with the solution", "key" in str(r.get("error")), r)
    call("POST", "refs/virustotal/key", {"key": "secret-key-55"})
    call("POST", "refs/virustotal/on", {})
    d = call("GET", "connect")
    v = next(s for s in d["sites"] if s["id"] == "virustotal")
    ok("Connections", "A saved key is never sent back", v["enabled"] and v["has_key"] and "secret-key-55" not in json.dumps(d), v)
    q = call("POST", "cases/%s/infra/ask" % c, {})
    ok("Connections", "Practice websites are never sent to a reference website", len(q["skipped"]) >= 8 and not sqlite3.connect(data / "app.db").execute("SELECT 1 FROM ref_answers WHERE value LIKE '%.test' OR value LIKE '%.invalid' OR value LIKE '198.51.%' OR value LIKE '203.0.113.%'").fetchall(), q)
    r = [call("POST", "refs/detect", {"address": a}) for a in ("https://127.0.0.1", "https://crt.sh", "nonsense")]
    ok("Connections", "Detection refuses private addresses, known websites and nonsense, each with a solution", all(b.get("ok") is False and b["fix"] for b in r), r)
    ok("Connections", "An analyst cannot change links or websites", all("error" in call("POST", a, {}, "analyst") for a in ("dblinks", "dblinks/%d/remove" % i, "refs/virustotal/off", "refs")))
    sys.path.insert(0, str(ROOT))
    from app import discover, refs
    ok("Connections", "The answers of the reference websites are read correctly (stored examples)", refs.cof(b'{"rrname":"a.com","rrdata":"1.1.1.1","rrtype":"A","time_first":1441356172,"time_last":1498016774}') == [{"k": "ip", "d": "a.com", "ip": "1.1.1.1", "first": "2015-09-04", "last": "2017-06-21"}]
       and refs.vt_res(b'{"data":[{"attributes":{"date":1441356172,"host_name":"b.com","ip_address":"1.1.1.1"}}]}', "1.1.1.1")[0]["d"] == "b.com" and refs.vt_domain(b'{"data":{"attributes":{"last_analysis_stats":{"malicious":3,"harmless":60}}}}', "b.com")[0]["bad"])
    ok("Connections", "An unknown answer is understood: a table, a list and a verdict", [f["d"] for f in discover.harvest(b"<html><table><tr><td>x.com</td><td>2026-01-02</td></tr></table></html>", "1.1.1.1")] == ["x.com"] and discover.harvest(b'{"items":["s.a.com"]}', "a.com")[0]["k"] == "sub" and discover.harvest(b'{"malicious":true}', "a.com")[0]["bad"])
    call("POST", "dblinks/%d/remove" % i, {})
    ok("Connections", "Removing a link removes its copy and leaves the database untouched", not call("GET", "cases/%s/infra" % c)["records"] and Path(p).exists())


def trust(data, c, full):
    """Confidence, retries and the decision of the officer."""
    d = call("GET", "tuning")
    ok("Confidence", "Weights, reliabilities, limits and retries can be read, three retries as the usual value", len(d["groups"]) == 4 and len(d["retry"]) == 7 and all(r["usual"] == 3 for r in d["retry"]))
    ok("Confidence", "A wrong value is refused with the reason, and an analyst cannot change anything", "0 to 99" in str(call("POST", "tuning", {"links": {"ip": 500}})) and "error" in call("POST", "tuning", {"links": {"ip": 5}}, "analyst"))
    ns = lambda: {r["confidence"] for g in call("GET", "cases/%s/infra" % c)["groups"] if g["key"] == "ns" for r in g["rows"]}
    a = ns()
    call("POST", "tuning", {"links": {"ns": 60}})
    b = ns()
    call("POST", "tuning/reset", {"part": "weights"})
    ok("Confidence", "A changed weight changes the connections at once, and the usual values come back", max(a) < 20 and min(b) > 50 and ns() == a, (a, b))
    s = next(x for x in full.values() if x["profile"]["score"]["flags"] > 2)
    i, x = s["id"], call("GET", "sites/%d" % s["id"])
    fl = [f for f in x["profile"]["flags"] if f["state"] == "hit"]
    ok("Confidence", "Every red flag has a confidence below 100%", all(0 < f["confidence"] < 100 for f in fl))
    low = min(fl, key=lambda f: f["confidence"])
    done = {}
    for k in ("accept", "modify", "reject", "further", "benign"):
        o = next(t[0] if isinstance(t, list) else t["id"] for t in x["types"] if (t[0] if isinstance(t, list) else t["id"]) not in (x["profile"]["classification"]["type"], "benign"))
        r = call("POST", "sites/%d/review" % i, {"decision": k, "website_type": o, "fingerprint": x["fingerprint"], "remarks": "Check " + k, "evidence": "Paper 7", "flags": {low["id"]: "confirmed"}})
        y = call("GET", "sites/%d" % i)
        done[k] = "id" in r and y["verified"]["state"] == {"accept": "Confirmed", "modify": "Confirmed", "reject": "Rejected", "further": "Pending", "benign": "Rejected"}[k] and y["reviews"][0]["remarks"] == "Check " + k and y["reviews"][0]["evidence"] == "Paper 7" and low["label"] in y["reviews"][0]["flags_text"]
    ok("(l)", "Accept, modify, reject, further examination and benign are all stored with remarks, evidence and flag decisions", all(done.values()), done)
    ok("(l)", "A red flag confirmed by a person counts in full", y["verified"]["score"]["points"] > x["profile"]["score"]["points"], (y["verified"]["score"], x["profile"]["score"]))
    ok("(l)", "A decision without remarks is refused, except accept", "remarks" in str(call("POST", "sites/%d/review" % i, {"decision": "reject", "fingerprint": x["fingerprint"]})).lower())
    sys.path.insert(0, str(ROOT))
    os.environ["PATROL_DATA"] = str(data)
    from app import store, tuning
    n = []

    def shaky(e, good):
        n.append(1)
        if len(n) < good:
            raise e
        return "fine"
    tuning.pause = lambda area, k: None
    r1 = tuning.again("refs", lambda: shaky(TimeoutError(), 4), lambda e: True)
    first = len(n)
    n.clear()
    try:
        tuning.again("refs", lambda: shaky(PermissionError(), 9), lambda e: not isinstance(e, PermissionError))
    except PermissionError:
        pass
    ok("Retries", "A passing failure is retried three times, a refusal is not", r1 == "fine" and first == 4 and len(n) == 1, (first, len(n)))
    t = [x["profile"]["capture"] for x in full.values() if x["profile"]["capture"] and x["profile"]["capture"]["outcome"] == "timeout"]
    if t:
        tr = store.one("SELECT attempts FROM jobs WHERE id=?", t[0]["job"])
        ok("Retries", "A website that timed out was tried as often as set", len(json.loads(tr["attempts"])) == 2, tr)


def engine_check(c, full):
    """The classification engine: twelve inputs, learning from a correction, taking a lesson back."""
    r = subprocess.run([sys.executable, str(ROOT / "tests" / "check_types.py")], capture_output=True, text=True, timeout=120)
    ok("Website type", "All checks of the engine and of learning passed (tests/check_types.py)", r.returncode == 0, r.stdout[-600:])
    for f, what in (("check_links.py", "The linking engine joins and separates complaints correctly"), ("check_excel.py", "Table files of 23 kinds are read correctly"), ("check_extract.py", "Hard spellings of websites, numbers and accounts are found"), ("check_flags.py", "Rare red flags work"), ("check_interrupt.py", "Lost connections, stops and a full disk lose no work")):
        r = subprocess.run([sys.executable, str(ROOT / "tests" / f)], capture_output=True, text=True, timeout=300)
        ok("Import and recognition", "%s (tests/%s)" % (what, f), r.returncode == 0, r.stdout[-600:] + r.stderr[-300:])
    x = call("GET", "sites/%d" % full["http://quick-loan-desk.test"]["id"])
    cl = x["profile"]["classification"]
    ok("Website type", "All twelve inputs are shown, each with signs or with the reason why it has none", len(cl["inputs"]) == 12 and all(i["signs"] or i["note"] for i in cl["inputs"]), cl["inputs"])
    old = call("GET", "learning")
    body = {"decision": "modify", "website_type": "fake_bank", "remarks": "Test of learning", "fingerprint": x["fingerprint"], "said": cl["type"]}
    ok("Website type", "A decision on an outdated recommendation is refused", call("POST", "sites/%d/review" % x["id"], {**body, "said": "crypto"}).get("HTTP") == 400)
    r = call("POST", "sites/%d/review" % x["id"], body)
    ch = r["learned"]["changed"]
    ok("Learning", "A correction lowers the signs that led to the wrong type and raises the right one", any(q["change"] < 0 for q in ch) and any(q["change"] > 0 for q in ch), r)
    now = call("GET", "learning")
    n = now["lessons"][0]
    ok("Learning", "The lesson is listed with officer, website and both types", n["url"] == x["url"] and n["who"] and not n["agreed"] and len(now["lessons"]) == len(old["lessons"]) + 1, n)
    ok("Learning", "Only an administrator can switch a lesson off", call("POST", "learning/%d/off" % n["id"], {}, "analyst").get("HTTP") == 403)
    ok("Learning", "A lesson that is switched off no longer counts", call("POST", "learning/%d/off" % n["id"], {})["signs"] == old["signs"])
    ok("Learning", "A value outside the limits is refused", call("POST", "learning", {"speed": 5000}).get("HTTP") == 400)


def config(c, full):
    k = call("GET", "rules")["rules"]
    k.pop("id")
    bad = json.loads(json.dumps(k))
    bad["levels"][1]["from"] = 90
    ok("Conditions", "Rules that make no sense are refused", call("POST", "rules", bad).get("HTTP") == 400)
    k["flags"].append({"id": "x_books", "group": "content", "label": "Added in the test", "weight": 5, "enabled": True, "keywords": [{"in": "page", "re": "used books"}]})
    k["website_types"].insert(0, {"id": "x_new", "label": "New test category", "fraud": "other", "signals": [{"re": "teen patti|job|invest|loan|profit", "in": "page", "w": 50}]})
    r = call("POST", "rules", k)
    book = full["http://chennai-books.test"]["id"]
    x = call("GET", "sites/%d" % book)
    call("POST", "sites/%d/review" % book, {"decision": "benign", "website_type": "benign", "remarks": "Test of a later change", "fingerprint": x["fingerprint"], "said": x["profile"]["classification"]["type"]})
    was = call("GET", "sites/%d" % book)["verified"]["state"]
    kept = {u: s["id"] for u, s in full.items() if call("GET", "sites/%d" % s["id"])["verified"]["state"] == "Pending"}
    i = {**{q: False for q in ("extract",)}, "intel": True, "infra": True, "payment": True, "risk": True, "classify": True}
    finish(call("POST", "automate", {"targets": [{"case": c}], "options": i})["batch"])
    f = {q["id"]: q["state"] for q in call("GET", "sites/%d" % full["http://chennai-books.test"]["id"])["profile"]["flags"]}
    new = [u for u, q in kept.items() if call("GET", "sites/%d" % q)["profile"]["classification"]["type"] == "x_new"]
    ok("Conditions", "A new red flag and a new category work without a program change", f.get("x_books") == "hit" and new, (r, f.get("x_books"), list(kept)))
    ok("(l)", "A changed analysis needs a new human verification", was == "Rejected" and call("GET", "sites/%d" % book)["verified"]["state"] == "Pending", was)
    call("POST", "rules/reset")


NOTICE = "2026-12-23"


def portal(data):
    H = lambda t: call("GET", "public/ticket/" + t, who="nobody")
    st = call("GET", "public/portal", who="nobody")
    ok("Portal", "The public page works without sign-in, the case data do not", st.get("on") and call("GET", "tickets", who="nobody").get("HTTP") == 401, st)
    bad = [call("POST", "public/complaint", {"consent": NOTICE, **b}, who="nobody").get("HTTP") for b in ({"text": "short"}, {"text": "x" * 40, "mobile": "12"}, {"text": "x" * 40, "website": "no address"}, {"text": "x" * 40, "audio": "unknown"}, {"text": "x" * 7000})]
    ok("Portal", "Incomplete or wrong entries are refused", bad == [400] * 5, bad)
    story = "எனக்கு வங்கி கேஒய்சி செய்ய குறுஞ்செய்தி வந்தது. sbi-kyc-update.test இணையதளத்தில் ஓடிபி கொடுத்தேன். ரூ.45,000 போய்விட்டது."
    a = call("POST", "public/complaint", {"consent": NOTICE, "text": story, "name": "=1+1", "mobile": "98765 43210", "amount": "45,000"}, who="nobody")
    ok("Portal", "A Tamil complaint gets a ticket number", str(a.get("ticket", "")).startswith("CP-"), a)
    end = until(lambda: H(a["ticket"]).get("progress") == 2, 400, 2)
    row = next(t for t in call("GET", "tickets")["tickets"] if t["ticket"] == a["ticket"])
    ok("Portal", "Registration starts the analysis without anybody pressing a button", end and row["run"] == "done" and row["sites"] == 1, row)
    ok("Portal", "The public sees progress only, no findings", set(H(a["ticket"])) == {"ticket", "registered", "progress", "requests"}, H(a["ticket"]))
    ok("Portal", "An unknown ticket is refused", H("CP-20260101-AAAAAAAA").get("HTTP") == 404)
    junk = call("PUT", "public/audio?name=a.webm&language=ta&consent=" + NOTICE, raw=b"not a sound", who="nobody")
    r = until(lambda: (lambda x: x["state"] != "working" and x)(call("GET", "public/audio/" + junk["id"], who="nobody")), 60)
    ok("Portal", "A damaged sound file is explained, not a crash", r["state"] == "failed" and r["error"], r)
    ok("Portal", "Other file types are refused", call("PUT", "public/audio?name=a.exe&language=ta&consent=" + NOTICE, raw=b"MZ", who="nobody").get("HTTP") == 400)
    wav = Path(__file__).parent / "tamil.wav"
    if st["speech"] and wav.exists():
        i = call("PUT", "public/audio?name=tamil.wav&language=ta&consent=" + NOTICE, raw=wav.read_bytes(), who="nobody")["id"]
        r = until(lambda: (lambda x: x["state"] != "working" and x)(call("GET", "public/audio/" + i, who="nobody")), 200)
        ok("Portal", "Tamil speech is written down on this computer", r["state"] == "done" and "சூரிய" in r["text"], r)
        b = call("POST", "public/complaint", {"consent": NOTICE, "text": r["text"], "website": "quick-loan-desk.test", "audio": i}, who="nobody")
        ok("Portal", "A spoken complaint gets a ticket and its analysis ends", until(lambda: H(b["ticket"]).get("progress") == 2, 400, 2), b)
        rec = list((data / "cases").rglob(b["ticket"] + "_recording.wav"))
        heard = list((data / "cases").rglob(b["ticket"] + "_machine_text.txt"))
        table = next((data / "cases").rglob(b["ticket"] + ".csv")).read_text(encoding="utf-8-sig")
        ok("Portal", "The machine's own text is kept apart, so a misheard address is not examined", heard and "machine" not in table, table)
        ok("Portal", "The recording is kept unchanged", rec and rec[0].read_bytes() == wav.read_bytes(), rec)
        ok("Portal", "A recording can be registered only once", call("POST", "public/complaint", {"consent": NOTICE, "text": r["text"], "audio": i}, who="nobody").get("HTTP") == 400)
    ok("Consent", "Without the tick no complaint and no recording is accepted", call("POST", "public/complaint", {"text": story}, who="nobody").get("HTTP") == 400 and call("PUT", "public/audio?name=a.wav&language=ta", raw=b"x", who="nobody").get("HTTP") == 400)
    ask = call("POST", "public/request", {"ticket": a["ticket"], "kind": "withdraw", "text": "please"}, who="nobody")
    r = next(x for x in call("GET", "requests") if x["ticket"] == a["ticket"])
    call("POST", "requests/%d/done" % r["id"], {"answer": "Checked"})
    ok("Consent", "A citizen can withdraw; the officer's answer is shown with the ticket", ask.get("ok") and H(a["ticket"])["requests"][0]["answer"] == "Checked", H(a["ticket"]))
    ok("Consent", "Requests need a valid ticket and are closed to outsiders", call("POST", "public/request", {"ticket": "CP-1", "kind": "delete"}, who="nobody").get("HTTP") == 404 and call("GET", "requests", who="nobody").get("HTTP") == 401)
    call("POST", "users", {"informed": True, "name": "mailuser", "email": "Mail.User@example.org", "password": "long-enough-2", "role": "viewer"})
    ok("Access", "Sign-in works with the email address and with the user name", all(call("POST", "login", {"name": n, "password": "long-enough-2"}, "nobody").get("name") == "mailuser" for n in ("mail.user@example.org", "mailuser")))
    call("POST", "tickets/off", {})
    ok("Portal", "An administrator can switch the page off", call("POST", "public/complaint", {"consent": NOTICE, "text": story}, who="nobody").get("HTTP") == 400)
    call("POST", "tickets/on", {})


def main():
    if isinstance(try_hello(), dict):
        sys.exit("Port %d is in use, probably by an earlier check. Close that one first." % PORT)
    data = Path(tempfile.mkdtemp(prefix="patrol_check_", dir=ROOT.parent))
    # Import in-process helpers against the same disposable database as the server subprocess.
    os.environ["PATROL_DATA"] = str(data)
    p = boot(data, "w")
    try:
        if not until(lambda: isinstance(try_hello(), dict), 40):
            sys.exit("The app did not start. See check_errors.log.")
        SPEED = {"retry": {k: {"times": 1, "wait": 0} for k in ("capture", "monitor", "domain")}}
        parts = sys.argv[1:]
        steps = [("access", lambda: access(data)), ("imports", lambda: imports(data)), ("captures", lambda: captures(data)), ("portal", lambda: portal(data)), ("runner", lambda: runner(data))]
        for n, f in steps:
            if not parts or n in parts or n == "access":
                guard(n, f)
            if n == "access":
                call("POST", "tuning", SPEED)  # one quick retry keeps this check short
        if not parts or "automation" in parts:
            r = guard("automation", lambda: automation(data))
            if r:
                guard("people", lambda: people(data, *r))
                guard("connections", lambda: connections(data, r[0], r[2]))
                guard("trust", lambda: trust(data, r[0], r[2]))
                guard("engine", lambda: engine_check(r[0], r[2]))
                guard("watching", lambda: watching(data, r[0], r[2]))
                guard("config", lambda: config(r[0], r[2]))
                p = guard("restart", lambda: restart(data, p, r[0])) or p
    finally:
        p.terminate()
        p.wait(20)
        for q in [data, *data.rglob("*")]:
            if q.is_dir() and not q.is_symlink():
                q.chmod(0o700)
        until(lambda: shutil.rmtree(data, ignore_errors=True) or not data.exists(), 20)  # a page process of the killed app may still be closing
    err = (ROOT / "check_errors.log").read_text().strip()
    ok("App", "No internal error in the server log", not err, err[-500:])
    (ROOT / "check_errors.log").unlink()
    good = sum(r[2] for r in results)
    print("\n%d of %d checks passed" % (good, len(results)))
    if not sys.argv[1:]:
        (ROOT / "CHECKLIST_RESULTS.md").write_text("# Check results\n\n%d of %d checks passed on %s.\nMade by `tests/check_all.py` on a fresh copy with practice websites and invented data.\n\n| Item | What was checked | Result |\n|---|---|---|\n%s\n" % (good, len(results), datetime.now().astimezone().strftime("%d %b %Y, %H:%M %Z"), "\n".join("| %s | %s | %s |" % (a, b, "Pass" if c else "FAIL: " + d[:200].replace("|", "/").replace("\n", " ")) for a, b, c, d in results)), encoding="utf-8")
    sys.exit(good != len(results))


def boot(data, mode):
    return subprocess.Popen([sys.executable, str(ROOT / "run.py"), "--demo", "--no-browser", "--port", str(PORT)], env={**os.environ, "PATROL_DATA": str(data)}, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=(ROOT / "check_errors.log").open(mode))


def runner(data):
    """Website runner, hosts and ports, one-click AI, roles with a name of their own, manual."""
    r = call("POST", "runner", {"url": "http://chennai-books.test/", "pages": 10}, "analyst")
    ok("Runner", "A website opens at once, without a second person", r.get("job") and r.get("case"), r)
    until(lambda: call("GET", "captures/%d/live" % r["job"], who="analyst")["status"] == "done", 200, 1)
    v = call("GET", "captures/%d/live" % r["job"], who="analyst")
    ok("Runner", "The steps carry pictures that can be opened", v["outcome"] == "ok" and any(x.get("pic") for x in v["events"]) and len(call("GET", "captures/%d/live/%s" % (r["job"], next(x["sha256"] for x in v["events"] if x.get("pic"))), who="analyst")) > 1000, v["outcome"])
    c = call("GET", "captures/%d" % r["job"], who="analyst")["record"]
    ok("Runner", "Every link is kept with the page it stands on", all(x["from"].startswith("http") for x in c["link_trail"]) and len(c["linked_pages"]) <= 10, len(c["link_trail"]))
    x = call("POST", "runner", {"url": "http://chennai-books.test/", "pages": 10}, "viewer")
    ok("Runner", "A viewer cannot open websites", "error" in x, x)
    x = call("POST", "runner", {"url": "http://127.0.0.1:%d/" % PORT, "pages": 10}, "analyst")
    if x.get("job"):
        until(lambda: call("GET", "captures/%d/live" % x["job"], who="analyst")["status"] == "done", 200, 1)
        x = call("GET", "captures/%d/live" % x["job"], who="analyst")
    ok("Runner", "This computer itself is not opened", "error" in x or x["outcome"] not in ("ok", "partial"), x.get("outcome") or x)
    a = call("GET", "model/auto")
    ok("AI", "The hardware is read and a model that fits is proposed", a["hardware"]["ram"] > 0 and a["choice"] in [m["name"] for m in a["models"]], a["hardware"])
    ok("AI", "Only an administrator can install it", "error" in call("POST", "model/auto", {}, "analyst"))
    u = call("POST", "users", {"name": "check-si", "password": "practice-only-1", "role": "viewer", "title": "Sub-Inspector", "informed": True})
    ok("Users", "A role can have a name of its own", any(x["name"] == "check-si" and x["title"] == "Sub-Inspector" and x["role"] == "viewer" for x in call("GET", "users")), u)
    m = urllib.request.urlopen(B.replace("/api/", "/") + "manual.pdf", timeout=20)
    ok("Manual", "The manual opens as a PDF", m.headers["Content-Type"] == "application/pdf" and m.read(5) == b"%PDF-")


def restart(data, p, c):
    """Kill the app in the middle of a run and start it again."""
    a = call("POST", "automate", {"targets": [{"case": c}], "options": {"capture": True, "extract": True, "txt": True, "reuse": False}}, "analyst")
    look = lambda: call("GET", "runs?batch=" + a["batch"])[0]
    until(lambda: look()["status"] == "running", 20)
    time.sleep(2)
    p.kill()
    p.wait(20)
    p = boot(data, "a")
    until(lambda: isinstance(try_hello(), dict), 40)
    for who in ("admin", "analyst", "viewer"):
        tok[who] = call("POST", "login", {"name": who, "password": ADMIN_PASSWORD if who == "admin" else "practice-only"})["token"]
    w = {x["url"]: x["state"] for x in call("GET", "monitor")["list"]}
    ok("Monitoring", "After a restart started websites go on and stopped ones stay stopped", w.get("http://lotus-trade.test") == "Started" and w.get("http://sbi-kyc-update.test") == "Stopped", w)
    r = finish(a["batch"])[0]
    ok("App", "A run cut off by a crash is taken up again after the restart and ends", r["status"] in ("done", "warnings") and r["restarts"] >= 1, (r["status"], r.get("restarts"), r["steps"]))
    r = finish(call("POST", "automate", {"targets": [{"case": c}], "options": {"capture": True, "extract": True, "txt": True}}, "analyst")["batch"])[0]
    ok("App", "The case works again after the restart", r["status"] in ("done", "warnings") and len(r["outputs"]) == 1, r["steps"])
    return p


def try_hello():
    try:
        return call("GET", "hello")
    except OSError:
        return None


def guard(name, f):
    try:
        return f()
    except Exception as e:
        import traceback
        ok("Script", "Part '%s' ran to the end" % name, False, "%r %s" % (e, traceback.format_exc()[-600:]))


if __name__ == "__main__":
    main()
