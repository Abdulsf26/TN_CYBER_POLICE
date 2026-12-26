"""The three outputs of a case or complaint: a ZIP with all evidence, a PDF report and a TXT result file (plus XLSX and CSV).

Every file inside the ZIP is listed with its SHA-256 and that list is signed (Ed25519). The finished files get a second signed
list next to them, and their hashes are written to the case log.
"""
import base64
import csv
import hashlib
import html
import io
import json
import os
import re
import shutil
import uuid
import zipfile
from datetime import datetime

from . import infra, config, knowledge, pipeline, profile, store

NOTE = "Classifications, red flags and scores are decision support, not findings. A person must verify them before any enforcement, takedown or blocking action."
FIELDS = ["Complaint ID", "URL", "Final URL", "Domain", "Website Type", "Fraud Type", "Blacklist Status", "Blacklist Source", "Domain Age", "Hosting/IP", "Payment Mode", "Payment Gateway", "Anonymous Transfer", "Suspicious Payment Indicator",
          "Payment Red Flags", "Website Red Flags", "Red-Flag Percentage", "Risk Level", "AI Confidence", "Evidence Available", "Human Verification", "Reviewer Remarks", "Action Recommended", "Date/Time"]


def e(x):
    return html.escape(str(x if x is not None else ""), quote=True)


def local(t):
    if not t:
        return "Not available"
    try:
        return datetime.fromisoformat(t).astimezone().strftime("%d %b %Y, %H:%M:%S %Z")
    except ValueError:
        return t


def age(days):
    return "Not available" if days is None else "%d days" % days if days < 730 else "%.1f years" % (days / 365.25)


def record(site, only=None):
    """The consolidated record of the requirement document, field by field."""
    p = json.loads(site["profile"]) if isinstance(site["profile"], str) else site["profile"]
    v = profile.verified(site)
    cap, it, pay, info, cls = p.get("capture") or {}, p.get("intel"), p.get("payment"), p.get("domain_info") or {}, p.get("classification")
    rej = {i for i, x in (v["review"]["flags"] if v["review"] and v["current"] else {}).items() if x == "rejected"}
    hits = [f for f in p.get("flags", []) if f["state"] == "hit" and f["id"] not in rej]
    pf, wf = [f["label"] for f in hits if f["group"] == "payment"], [f["label"] for f in hits if f["group"] != "payment"]
    count = lambda xs, done: "%d: %s" % (len(xs), "; ".join(xs)) if xs else "0" if done else "Not assessed"
    refs = [c["ref"] for c in p.get("complaints") or profile.complaints_of(site["id"])]
    comp = only["ref"] + (" (also named in %s)" % ", ".join(r for r in refs if r != only["ref"]) if len(set(refs)) > 1 else "") if only else ", ".join(refs) or "Not from a complaint"
    r = v["review"]
    changed = r and v["current"] and r["decision"] in ("modify", "benign")
    ips = "; ".join("%s (%s%s)" % (i["ip"], i.get("organisation") or i.get("as_name") or "owner unknown", ", " + i["asn"] if i.get("asn") else "") for i in info.get("ips", []))
    if not ips and cap.get("outcome") == "dns_failure":
        ips = "The name does not resolve"
    act = "Other (no action: benign)" if r and v["current"] and r["decision"] == "benign" else "Verify" if r and v["current"] and r["decision"] in ("reject", "further") else p.get("action") or "Verify"
    sc = v["score"]
    yes = lambda b: "Yes" if b else "No"
    out = [comp, site["url"], cap.get("scheme") and p.get("final_url") or "Not reached" + (": " + cap["detail"] if cap.get("detail") else ""), site["domain"],
           (cls["type_label"] if cls else "Not assessed") + (" | Verified as: " + r["type_label"] if changed else ""), (cls["fraud_label"] if cls else "Not assessed") + (" | Verified as: " + r["fraud_label"] if changed else ""),
           {"Confirmed Blacklisted": "Yes (Confirmed Blacklisted)", "Reported": "Yes (Reported)", "Suspected": "Yes (Suspected)", "Not Found": "No (Not Found)", "Unknown": "Unknown"}[it["blacklist"]] if it else "Unknown (not checked)",
           "; ".join(dict.fromkeys(h["source"] for h in it["blacklist_hits"])) if it and it["blacklist_hits"] else "None", age(p.get("domain_age_days")), ips or "Not available",
           "Not assessed" if pay is None else ", ".join(pay["modes"]) or "None shown", "Not assessed" if pay is None else ", ".join(dict.fromkeys(g["name"] + (" (%s)" % g["domain"] if g["domain"] else " (named on the page only)") for g in pay["gateways"])) or "Not identified",
           "Not assessed" if pay is None else yes(pay.get("anonymous")), "Not assessed" if pay is None else yes(pf), count(pf, pay is not None), count(wf, sc is not None),
           "%d%% (%d red flags of %d applicable criteria). Weighted risk score: %d of 100" % (share(sc), sc["flags"], sc["applicable"], sc["percent"]) if sc else "Not assessed", sc["level"] if sc else "Not assessed",
           "%d%%" % round(cls["confidence"] * 100) if cls else "Not assessed", yes(cap.get("screenshot_sha256")) if cap else "No", v["state"] + (" (requires further examination)" if r and v["current"] and r["decision"] == "further" else " (the analysis changed after the last review)" if r and not v["current"] else ""),
           " ".join(r["remarks"].split()) or "None" if r else "None", act, local(cap.get("accessed"))]
    return list(zip(FIELDS, out))


def share(sc):
    """Red-flag percentage: flags found of the criteria that could be checked, each counted once."""
    return sc.get("flag_percent", round(100 * sc["flags"] / sc["applicable"]) if sc["applicable"] else 0)


def how(sc):
    if sc.get("method") == "evidence":
        return "How the score is made: each flag adds weight x confidence x severity. Further flags about the same fact add less. %.1f points give a score of %d of 100." % (sc["points"], sc["percent"])
    return "How the score is made: %.1f points of %d possible give a score of %d of 100." % (sc["points"], sc["possible"], sc["percent"])


def gather(case_id, cid):
    case = store.one("SELECT * FROM cases WHERE id=?", case_id)
    comp = store.one("SELECT * FROM complaints WHERE id=?", cid) if cid else None
    ss = profile.sites(case_id, cid)
    comps = [comp] if comp else store.rows("SELECT * FROM complaints WHERE case_id=? ORDER BY id", case_id)
    return case, comp, comps, ss


def indicators(case_id, comps):
    """Identifiers named in complaints other than website addresses, with whose they are."""
    if not comps:
        return store.rows("SELECT type,value,role,COUNT(*) AS n,'' AS ref FROM entities WHERE case_id=? AND type IN ('phone','email','upi','bank_account','social','crypto_wallet','apk','ifsc') GROUP BY type,value ORDER BY type,value LIMIT 500", case_id)
    m = {(c["source_id"], c["tbl"], c["row"]): c["ref"] for c in comps}
    seen = {}
    for r in store.rows("SELECT type,value,role,source_id,tbl,row FROM entities WHERE case_id=? AND type IN ('phone','email','upi','bank_account','social','crypto_wallet','apk','ifsc','organisation','impersonated_authority')", case_id):
        k = (r["source_id"], r["tbl"], r["row"])
        if k in m:
            seen.setdefault((r["type"], r["value"]), {"type": r["type"], "value": r["value"], "role": r["role"], "refs": []})["refs"].append(m[k])
    return [{**v, "ref": ", ".join(dict.fromkeys(v["refs"]))} for _, v in sorted(seen.items())]


def text_file(case, comp, comps, ss):
    w = max(map(len, FIELDS)) + 2
    out = ["CYBER PATROLLING RESULT", "=" * 60, "Case: %s (%s)" % (case["title"], case["id"])]
    if comp:
        out += ["Complaint: %s" % comp["ref"], "Complaint date: %s" % (comp["date"] or "Not given"), "Crime additional information: %s" % " ".join((comp["narrative"] or "").split())]
    out += ["Generated: %s" % local(store.now()), "Websites: %d" % len(ss), "Scoring rules: version %s, id %s" % (knowledge.get()["version"], knowledge.get()["id"]), NOTE, ""]
    for i, s in enumerate(ss, 1):
        out += ["-" * 60, "WEBSITE %d OF %d" % (i, len(ss)), "-" * 60]
        out += ["%s %s" % ((k + ":").ljust(w), v) for k, v in record(s, comp)]
        p = json.loads(s["profile"])
        sha = (p.get("capture") or {}).get("screenshot_sha256")
        out += ["%s %s" % ("Screenshot SHA-256:".ljust(w), sha or "No screenshot"), "", "Reasons for each red flag:"]
        out += ["  - %s: %s" % (f["label"], f["reason"]) for f in p.get("flags", []) if f["state"] == "hit"] or ["  None"]
        out.append("")
    ids = indicators(case["id"], comps)
    out += ["-" * 60, "OTHER IDENTIFIERS", "-" * 60] + (["%s | %s | %s%s" % (x["type"], x["value"], x["ref"] or "not from a complaint", " | belongs to the complainant" if x["role"] == "complainant" else "") for x in ids] or ["None"])
    named = {c["id"] for s in ss for c in json.loads(s["profile"]).get("complaints", [])}
    none = [c["ref"] for c in comps if c["id"] not in named]
    if none and not comp:
        out += ["", "Complaints without a website address: " + ", ".join(none)]
    return "\r\n".join(out) + "\r\n"


CSS = """@page{size:A4}*{box-sizing:border-box}body{font:9.6pt/1.45 "Noto Sans","Segoe UI","Nirmala UI",Arial,FreeSans,sans-serif;color:#182838;margin:0}
h1{font-size:20pt;line-height:1.2;margin:0 0 4pt}h2{font-size:13pt;margin:18pt 0 6pt;break-after:avoid}h3{font-size:10.5pt;margin:12pt 0 4pt;break-after:avoid}p{margin:0 0 6pt}
table{border-collapse:collapse;width:100%;margin:0 0 8pt}th,td{border-bottom:.6pt solid #d5dee6;padding:3.2pt 5pt;text-align:left;vertical-align:top}i.x{font-style:normal;overflow-wrap:anywhere}.mono{overflow-wrap:anywhere}th{color:#4a5b6b;font-size:8.6pt}tr{break-inside:avoid}
.links td:first-child{width:27%}.links td:last-child{width:14%}.rec td:first-child{width:31%;color:#4a5b6b}.site{break-before:page}.mono{font-family:"DejaVu Sans Mono",Consolas,monospace;font-size:7.8pt}.soft{color:#4a5b6b}
.lv{font-weight:700;padding:1pt 6pt;border-radius:3pt;white-space:nowrap}.Critical{background:#a3261f;color:#fff}.High{background:#f6d5d1;color:#7d1610}.Medium{background:#fff0a6;color:#5c4700}.Low{background:#dff1ec;color:#0b5b50}
.note{border:1pt solid #4a5b6b;padding:6pt 9pt;margin:8pt 0}img.shot{width:100%;max-height:150mm;object-fit:cover;object-position:top;border:.6pt solid #9fb0bf}.qr{width:32mm;border:.6pt solid #9fb0bf}.big{font-size:22pt;font-weight:700;line-height:1.1}
.sum{display:grid;grid-template-columns:repeat(4,1fr);gap:8pt;margin:8pt 0}.sum>div{border-top:.6pt solid #182838;padding:5pt 0}"""


def long(x):
    """Let only long unbroken text such as addresses wrap inside; normal words stay whole."""
    return " ".join("<i class=x>%s</i>" % e(w) if len(w) > 16 else e(w) for w in str(x if x is not None else "").split(" "))


def tab(head, rows, empty="None."):
    if not rows:
        return "<p class=soft>%s</p>" % e(empty)
    return "<table>%s%s</table>" % ("<tr>" + "".join("<th>%s</th>" % e(h) for h in head) + "</tr>" if head else "", "".join("<tr>" + "".join("<td>%s</td>" % (c if isinstance(c, Raw) else long(c)) for c in r) + "</tr>" for r in rows))


class Raw(str):
    """Markup made here. Everything else is escaped."""


def lv(x):
    return Raw('<span class="lv %s">%s</span>' % (e(x), e(x))) if x else "Not assessed"


COLOUR = {"New": "#1d6fe0", "Previously Reported": "#f08a00", "Blacklisted": "#d01622", "Under Monitoring": "#7a35c9", "Previously Actioned": "#111111", "Whitelisted or Benign": "#16924f"}


def standing(x):
    """Standing in our own lists: a small coloured circle and the name in capitals. An SVG, so it prints in colour."""
    return Raw('<span style="white-space:nowrap;font-weight:700"><svg width="9" height="9" viewBox="0 0 10 10" style="margin-right:4px"><circle cx="5" cy="5" r="5" fill="%s"/></svg>%s</span>' % (COLOUR.get(x, "#6b7280"), e(x.upper()))) if x else "Not checked"


def data_uri(path, mime):
    return "data:%s;base64,%s" % (mime, base64.b64encode(path.read_bytes()).decode())


def report(case, comp, comps, ss, run, thumbs):
    recs = [(s, json.loads(s["profile"]), profile.verified(s), dict(record(s, comp))) for s in ss]
    levels = [v["score"]["level"] for _, _, v, _ in recs if v["score"]]
    title = "Complaint report: " + comp["ref"] if comp else "Case report: " + case["title"]
    h = ["<!doctype html><html lang=en><meta charset=utf-8><title>%s</title><style>%s</style><body>" % (e(title), CSS), "<h1>%s</h1><p class=soft>%s</p>" % (e(title), e("Cyber patrolling and digital intelligence. Generated %s." % local(store.now()))),
         "<div class=sum>" + "".join("<div><div class=big>%d</div>%s</div>" % (n, e(t)) for n, t in ((len(comps), "complaints" if len(comps) != 1 else "complaint"), (len(ss), "websites" if len(ss) != 1 else "website"), (sum(x in ("High", "Critical") for x in levels), "at high or critical risk"), (sum(v["state"] == "Pending" for _, _, v, _ in recs), "waiting for human verification"))) + "</div>",
         "<div class=note>%s</div>" % e(NOTE), "<h2>Case</h2>", tab(None, [("Case", case["title"]), ("Case folder", case["id"]), ("Analyst", case["analyst"]), ("Purpose", case["purpose"]), ("Run started by", "%s, %s" % (run["who"], local(run["created"]))), ("Scoring rules", "Version %s, id %s" % (knowledge.get()["version"], knowledge.get()["id"]))]).replace("<table>", "<table class=rec>", 1)]
    if comp:
        h += ["<h2>Complaint</h2>", tab(None, list(json.loads(comp["fields"]).items())).replace("<table>", "<table class=rec>", 1)]
    h += ["<h2>Websites</h2>", tab(["No.", "Website", "Recommended type", "Risk", "Red flags", "Local status", "Verification", "Action"], [(i, s["url"], r["Website Type"], lv(v["score"]["level"]) if v["score"] else "Not assessed", "%d of %d (%d%%). Score %d" % (v["score"]["flags"], v["score"]["applicable"], share(v["score"]), v["score"]["percent"]) if v["score"] else "", standing((p.get("intel") or {}).get("status")), v["state"], r["Action Recommended"]) for i, (s, p, v, r) in enumerate(recs, 1)], "No website address was found.")]
    if not comp:
        by = {}
        for s, p, _, _ in recs:
            for c in p.get("complaints", []):
                by.setdefault(c["id"], []).append(s["url"])
        h += ["<h2>Complaints</h2>", tab(["Complaint", "Date", "Category", "Websites"], [(c["ref"], c["date"], c["category"], ", ".join(by.get(c["id"], [])) or "No address given") for c in comps], "No complaint file was imported.")]
    ids = indicators(case["id"], comps)
    h += ["<h2>Other identifiers</h2>", tab(["Type", "Value", "Named in", "Belongs to"], [(x["type"].replace("_", " "), x["value"], x["ref"], {"complainant": "Complainant", "suspect": "Suspect"}.get(x["role"], "Not stated")) for x in ids[:150]])]
    net = {g["key"]: g for g in infra.case(ss)["groups"]}
    h += ["<h2>Connected infrastructure</h2>", tab(["Cluster", "Joined by"], [(", ".join(d["domain"] for d in g["domains"][:20]), ", ".join(g["joined"])) for g in net["clusters"]["rows"][:40]], "No infrastructure cluster was found."),
          "<h3>Related domains, strong and medium connections</h3>", tab(["Website", "Related domain", "Why", "Strength"], [(r["site"], r["other"], "; ".join(r["reasons"][:4]), r["strength"]) for r in net["related"]["rows"] if r["strength"] != "weak"][:80], "None."),
          "<h3>IP address history</h3>", tab(["Website", "IP address", "First seen", "Last seen", "Source"], [(r["site"], r["what"], r["first"], r["last"], ", ".join(r["sources"])) for r in net["history"]["rows"][:80]], "None.")]
    for i, (s, p, v, r) in enumerate(recs, 1):
        cap, info, pay, it, rel, cls = p.get("capture") or {}, p.get("domain_info") or {}, p.get("payment"), p.get("intel"), p.get("infrastructure"), p.get("classification")
        h += ["<section class=site><h2>Website %d: %s</h2>" % (i, e(s["url"]))]
        if info.get("practice"):
            h.append("<p class=soft>Practice website. Its domain details are invented for the demonstration.</p>")
        rec = [(k, lv(x) if k == "Risk Level" and v["score"] else x) for k, x in r.items()]
        h += [tab(None, rec).replace("<table>", "<table class=rec>", 1)]
        if v["score"] and v["score"]["raised_by"]:
            h.append("<p>The level was raised to %s because of: %s.</p>" % (e(v["score"]["level"]), e(", ".join(v["score"]["raised_by"]))))
        if cls:
            h += ["<h3>Why this category</h3><p>%s</p>" % e("; ".join(cls["why"])), ("<p class=soft>Also considered: %s</p>" % e(", ".join(a["label"] for a in cls["alternatives"])) if cls["alternatives"] else "")]
            if cls.get("inputs"):
                h.append("<h3>What each input said about the type</h3><table><tr><th>Input</th><th>Points for the type</th><th>Points for harmful</th><th>Main signs</th></tr>%s</table>" % "".join("<tr><td>%s</td><td>%+.1f</td><td>%+.1f</td><td>%s</td></tr>" % (e(i["name"]), i["type"], i["harm"], e("; ".join(x["say"] for x in i["signs"][:4]) or i["note"])) for i in cls["inputs"]))
            m = cls.get("model")
            if m:
                h.append("<p>%s</p>" % e("Model %s: %s" % (m["model"], m.get("error") or "%s (%s). %s" % (m["type_label"], "agrees" if m["agrees"] else "differs from the rules", m["reason"]))))
        h += ["<h3>Red flags found</h3>", "<p class=soft>%s</p>" % e(how(v["score"])) if v["score"] else "", tab(["Red flag", "Group", "Weight", "Adds to the score", "Confidence", "Reason", "Reviewer"], [(f["label"], knowledge.GROUPS[f["group"]], f["weight"], ((v["score"] or {}).get("adds") or {}).get(f["id"], 0), "%d%%" % f["confidence"] if f.get("confidence") else "Not rated", f["reason"], (v["review"]["flags"].get(f["id"], "not marked") if v["review"] and v["current"] else "Pending")) for f in p.get("flags", []) if f["state"] == "hit"], "None.")]
        na = [f["label"] for f in p.get("flags", []) if f["state"] == "na"]
        if na:
            h.append("<p class=soft>%s</p>" % e("Not counted because they could not be checked (%d): %s." % (len(na), "; ".join(na))))
        if s["id"] in thumbs:
            h += ["<h3>Screenshot</h3><img class=shot src='%s'><p class=soft>Top part of the page, taken %s. SHA-256 of the full original:<br><span class=mono>%s</span></p>" % (thumbs[s["id"]], e(local(cap["accessed"])), e(cap["screenshot_sha256"]))]
        elif cap:
            h.append("<h3>Capture</h3><p>%s</p>" % e("%s: %s" % (cap["outcome"].replace("_", " ").capitalize(), cap["detail"])))
        if cap.get("forms") or cap.get("contacts"):
            h += ["<h3>Page elements</h3>", tab(["Element", "Detail"], [(f["kind"], "%s; sends to %s" % (", ".join(f["fields"]), f["sends_to"])) for f in cap.get("forms", [])] + [("Contact", "%s %s" % (c["type"], c["value"])) for c in cap.get("contacts", [])[:20]] + [("Claim: " + c["claim"], c["quotes"][0]) for c in cap.get("claims", [])])]
        if pay and pay["present"]:
            ps = pay["score"]
            h += ["<h3>Payment</h3>", tab(None, [("Payment mode", ", ".join(pay["modes"])), ("Payment gateway", "; ".join(("Named on the page only, no connection seen: " if g["named_only"] else "Identified: ") + g["name"] for g in pay["gateways"] if g["known"]) or "Not identified"), ("Gateway domain", ", ".join(g["domain"] for g in pay["gateways"] if g["domain"]) or "Not available"), ("Beneficiary information", "Visible: " + ", ".join(pay["beneficiaries"]) if pay["beneficiaries"] else "Not visible"), ("Payment identifiers", ", ".join(x["value"] for x in pay["ids"]) or "None"),
                  ("Anonymous payment indicator", "Yes" if pay["anonymous"] else "No"), ("Suspicious payment indicator", "Yes" if pay["suspicious"] else "No"), ("Illegal/unauthorised gateway indicator", pay["unauthorised"]), ("Payment red flags", "%d of %d applicable criteria (%d%%)" % (ps["flags"], ps["applicable"], share(ps))), ("Payment risk score", "%d of 100" % ps["percent"]), ("Human verification", v["state"])]).replace("<table>", "<table class=rec>", 1)]
            for q in pay["qr"]:
                f = store.case_dir(s["case_id"]) / "results" / ("site_%d" % s["id"]) / q["image"]
                if f.exists():
                    h.append("<table><tr><td style='width:36mm'><img class=qr src='%s'></td><td>QR code content: %s<br>SHA-256 <span class=mono>%s</span></td></tr></table>" % (data_uri(f, "image/png"), e(q["payload"]), e(q["sha256"])))
        reg, tls, dns = info.get("registration") or {}, info.get("tls") or {}, info.get("dns") or {}
        if info:
            h += ["<h3>Domain</h3>", tab(None, [(a, b) for a, b in (("Registrar", reg.get("registrar") or reg.get("error") or "Not available"), ("Registered / expires", "%s / %s" % ((reg.get("created") or "not available")[:10] if reg.get("created") else "not available", reg["expires"][:10] if reg.get("expires") else "not available")), ("Domain status", ", ".join(reg.get("status") or []) or "Not available"), ("Registrant", ", ".join(reg.get("registrant") or []) or "Hidden or not available"), ("Abuse contact", reg.get("abuse_email") or "Not available"), ("Legal/contact e-mail", reg.get("contact_email") or "Not available"),
                  ("Nameservers", ", ".join(dns.get("NS", [])) or "None"), ("Mail servers (MX)", ", ".join(dns.get("MX", [])) or "None"), ("Hosting", "; ".join("%s, %s %s, %s, abuse contact %s" % (x["ip"], x.get("organisation") or "owner unknown", x.get("asn") or "", x.get("country") or "", x.get("abuse_email") or "not available") for x in info.get("ips", [])) or "None"), ("CDN or proxy", p.get("cdn") or "None recognised"),
                  ("TLS certificate", "%s, valid %s to %s%s" % (tls["issuer"], tls["valid_from"][:10], tls["valid_to"][:10], "" if tls.get("trusted") else ", NOT trusted: " + (tls.get("problem") or "")) if tls.get("issuer") else tls.get("error") or "Not available"), ("Looked up", local(info["time"])))]).replace("<table>", "<table class=rec>", 1)]
        if it:
            h += ["<h3>Local intelligence</h3>", tab(None, [("Status", standing(it["status"])), ("Blacklist", it["blacklist"]), ("Sources checked", ", ".join("%s (%d entries, reliability %d%%)" % (x["name"], x["entries"], x["reliability"] * 100) for x in it["lists_checked"]) or "None loaded")]).replace("<table>", "<table class=rec>", 1),
                  tab(["Entry", "Status", "Source", "Date", "Reason", "Reference"], [(x["value"], x["status"], x["source"], x["date"], x["reason"] or x["category"], x["ref"]) for x in it["previous"][:12]], "No earlier entry.")]
            if it["lookalikes"]:
                h.append(tab(["Resembles", "How"], [(a["of"], a["how"]) for a in it["lookalikes"][:10]]))
        if rel and rel["related"]:
            h += ["<h3>Related domains</h3>", tab(["Domain", "Connection", "Known"], [(o["domain"], "; ".join("%s (%s)" % (l["relation"], l["detail"]) for l in o["links"][:5]), "Blacklisted" if o["blacklisted"] else "Reported" if o["known_bad"] else "") for o in rel["related"][:20]]).replace("<table>", "<table class=links>", 1)]
        if v["review"]:
            x = v["review"]
            h += ["<h3>Human verification</h3>", tab(None, [("Decision", {"accept": "Accepted", "modify": "Category changed", "reject": "Rejected", "benign": "Benign / false positive", "further": "Requires further examination"}[x["decision"]] + ("" if v["current"] else " (before the latest analysis)")), ("By", "%s, %s" % (x["who"], local(x["time"]))), ("Website type", x["type_label"]), ("Fraud type", x["fraud_label"]), ("Remarks", x["remarks"] or "None"), ("Supporting evidence", x["evidence"] or "None")]).replace("<table>", "<table class=rec>", 1)]
        h.append("</section>")
    h += ["<section class=site><h2>Integrity</h2><p>%s</p>" % e("Originals are hashed on arrival, stored encrypted (AES-256-GCM) and listed in a signed hash list (Ed25519). The ZIP file contains a SHA-256 for each file and a signature over that list."), tab(["Evidence", "SHA-256"], [(x["name"], Raw("<span class=mono>%s</span>" % e(x["sha256"] or "none"))) for x in sources_in(case["id"], ss, comp)]), "</section></body></html>"]
    return "\n".join(h)


def sources_in(case_id, ss, comp):
    caps = {json.loads(s["profile"]).get("capture", {}).get("job") if json.loads(s["profile"]).get("capture") else s["job_id"] for s in ss} - {None}
    ids = {j["source_id"] for j in store.rows("SELECT id,source_id FROM jobs WHERE case_id=?", case_id) if j["id"] in caps}
    rows = store.rows("SELECT id,name,kind,folder,path,sha256,size,status,sealed,created FROM sources WHERE case_id=? ORDER BY id", case_id)
    # A complaint package must not carry the other complainants' data, so the import file is only named by its hash.
    return [r for r in rows if r["id"] in ids or r["kind"] != "capture" and (not comp or r["id"] == comp["source_id"] or r["kind"] == "audio" and r["name"].startswith(comp["ref"]))]


def zip_add(z, listed, name, data=None, path=None):
    h, n = hashlib.sha256(), 0
    info = zipfile.ZipInfo(name, datetime.now().timetuple()[:6])
    info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
    with z.open(info, "w", force_zip64=True) as out, (open(path, "rb") if path else io.BytesIO(data)) as src:
        for b in iter(lambda: src.read(1 << 20), b""):
            h.update(b)
            n += len(b)
            out.write(b)
    listed[name] = {"sha256": h.hexdigest(), "size": n}


def package(zpath, case, comp, comps, ss, extra, work):
    d, listed = store.case_dir(case["id"]), {}
    src = sources_in(case["id"], ss, comp)
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in extra:
            zip_add(z, listed, p.name, path=p)
        zip_add(z, listed, "case.json", json.dumps({"case": case, "complaint": comp and comp["ref"], "sources": [{k: v for k, v in s.items() if k != "path"} for s in src]}, ensure_ascii=False, indent=1).encode())
        zip_add(z, listed, "complaints.json", json.dumps([{**{k: c[k] for k in ("ref", "date", "category", "narrative")}, "fields": json.loads(c["fields"])} for c in comps], ensure_ascii=False, indent=1).encode())
        for s in src:
            v = d / "vault" / str(s["id"])
            for n in ("hashes.json", "hashes.sig"):
                if (v / n).exists():
                    zip_add(z, listed, "signed_hash_lists/%d/%s" % (s["id"], n), path=v / n)
            if s["kind"] == "capture":
                base = config.Path(s["path"])
                for p in sorted(base.rglob("*")):
                    if p.is_file():
                        zip_add(z, listed, "captures/%s/%s" % (base.name, p.relative_to(base).as_posix()), path=p)
                if (base / "clone.json").exists():  # the same website once more, as a folder that opens
                    from . import clone
                    for name, data in clone.Copy(base).items():
                        zip_add(z, listed, "website_copy/%s/%s" % (base.name, name), data)
            elif not comp and s["status"] != "quarantined" and s["path"] and os.path.exists(s["path"]):
                zip_add(z, listed, "sources/%d_%s" % (s["id"], store.safe_name(config.Path(s["path"]).name)), path=s["path"])
        for s in ss:
            shot = json.loads(s["profile"]).get("capture") or {}
            f = d / "captures" / (shot.get("folder") or "none") / "screenshot.png"
            if f.exists():
                zip_add(z, listed, "screenshots/%s_site_%d.png" % (re.sub(r"[^\w.-]", "_", s["host"]), s["id"]), path=f)
            r = d / "results" / ("site_%d" % s["id"])
            for p in sorted(r.glob("*")) if r.exists() else ():
                zip_add(z, listed, "websites/site_%d/%s" % (s["id"], p.name), path=p)
            for p in sorted((d / "notices").glob("site_%d_*" % s["id"])) if (d / "notices").exists() else ():
                zip_add(z, listed, "notices/" + p.name, path=p)
        if not comp:
            for p in sorted((d / "results").glob("source_*.json")):
                zip_add(z, listed, "results/" + p.name, path=p)
            zip_add(z, listed, "logs/audit.jsonl", path=d / "logs" / "audit.jsonl")
        zip_add(z, listed, "README.txt", ("How to check this package\r\n\r\n1. Unpack it and run in the folder:  sha256sum -c SHA256SUMS.txt\r\n   (Windows: Get-FileHash -Algorithm SHA256 <file> and compare)\r\n2. SHA256SUMS.txt.sig is an Ed25519 signature (Base64) over SHA256SUMS.txt.\r\n   signing.pub is the public key (Base64, 32 bytes). Compare that key with the one shown in the app.\r\n\r\n"
                 "Files from websites are untrusted. page.mhtml and *.saved must only be opened on an isolated computer.\r\n\r\n" + NOTE + "\r\n").encode())
        sums = work / "SHA256SUMS.txt"
        sums.write_text("".join("%s  %s\n" % (v["sha256"], k) for k, v in sorted(listed.items())), encoding="utf-8", newline="\n")
        signed = sign(sums)
        z.write(sums, sums.name)
        for p in signed:
            z.write(p, p.name)
    for p in [sums, *signed]:
        p.unlink()
    return len(listed)


def sign(path):
    r = json.loads(pipeline.worker("seal", stdin=json.dumps({"op": "sign", "keys": str(config.KEYS), "path": str(path)})).stdout or '{"ok":false,"error":"The signer stopped"}')
    if not r["ok"]:
        raise RuntimeError(r["error"])
    return [path.with_name(path.name + ".sig"), path.with_name("signing.pub")]


def table_rows(ss, comp):
    return [[v for _, v in record(s, comp)] for s in ss]


def csv_bytes(head, rows):
    f = io.StringIO()
    w = csv.writer(f)
    w.writerow(head)
    for r in rows:
        w.writerow(["'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" else v for v in r])
    return f.getvalue().encode("utf-8-sig")


def sheets(case, comp, comps, ss):
    flags = [[s["url"], f["label"], knowledge.GROUPS[f["group"]], {"hit": "Yes", "clear": "No", "na": "Not applicable"}[f["state"]], f["weight"], f.get("confidence") or "", f["reason"]] for s in ss for f in json.loads(s["profile"]).get("flags", [])]
    al = store.rows("SELECT a.*, s.url FROM alerts a JOIN sites s ON s.id=a.site_id WHERE a.case_id=? ORDER BY a.id DESC", case["id"])
    ids = {s["id"] for s in ss}
    return [{"name": "Websites", "head": FIELDS, "rows": table_rows(ss, comp)}, {"name": "Red flags", "head": ["URL", "Red flag", "Group", "Present", "Weight", "Confidence (%)", "Reason"], "rows": flags},
            {"name": "Complaints", "head": ["Complaint", "Date", "Category", "Crime additional information"], "rows": [[c["ref"], c["date"], c["category"], c["narrative"]] for c in comps]},
            {"name": "Identifiers", "head": ["Type", "Value", "Named in", "Belongs to"], "rows": [[x["type"], x["value"], x["ref"], x["role"]] for x in indicators(case["id"], comps)]},
            {"name": "Changes", "head": ["Time", "URL", "Change", "Level", "Before", "After"], "rows": [[a["time"], a["url"], a["kind"], a["level"], a["old"], a["new"]] for a in al if a["site_id"] in ids]},
            {"name": "Infrastructure", "head": ["Group", "Website", "Connected domain", "What is shared", "First seen", "Last seen", "Strength", "Sources"], "rows": infra.flat(ss)[1]}]


def render(job, timeout=300):
    pipeline.worker_json("render", stdin=json.dumps(job, ensure_ascii=False), timeout=timeout)


def print_pdf(page, out, footer):
    tmp = config.DATA / "tmp" / (uuid.uuid4().hex + ".html")
    tmp.write_text(page, encoding="utf-8")
    try:
        render({"op": "pdf", "html": str(tmp), "out": str(out), "footer": e(footer)})
    finally:
        tmp.unlink(missing_ok=True)


SINGLE = "single_files"


def build(case_id, cid, opt, run, tell=lambda t: None):
    """Write the chosen files. Returns (folder, [{name,size,sha256}], problems)."""
    case, comp, comps, ss = gather(case_id, cid)
    folder = store.date_time_id()
    d = store.case_dir(case_id) / "outputs" / folder
    d.mkdir(parents=True)
    whose = comp or (comps[0] if len(comps) == 1 else None)
    base = re.sub(r"[^\w-]+", "_", whose["ref"] if whose else "CASE-" + case_id.rsplit("_", 1)[-1]).strip("_")[:60]
    pack = "%s_%s" % (base, datetime.now().strftime("%Y-%m-%d"))
    n = sum(1 for p in d.parent.glob("*/%s*.zip" % pack))
    pack += "_%d.zip" % (n + 1) if n else ".zip"  # a second run on the same day must not hide the first
    made, problems = [], []
    steps = [p for p in [store.case_dir(case_id) / "results" / ("run_%d_steps.json" % run["id"])] if p.exists()]
    tables, tab_dir = sheets(case, comp, comps, ss), None

    def part(key, label, fn):
        if not opt.get(key):
            return
        tell(label)
        try:
            made.append(fn())
        except (RuntimeError, OSError) as x:
            problems.append("%s failed: %s" % (label, x))

    def txt():
        p = d / (base + "_results.txt")
        p.write_bytes(text_file(case, comp, comps, ss).encode("utf-8-sig"))
        return p

    def pdf():
        thumbs, pairs, tmp = {}, [], config.DATA / "tmp" / uuid.uuid4().hex
        tmp.mkdir()
        try:
            for s in ss:
                f = store.case_dir(case_id) / "captures" / ((json.loads(s["profile"]).get("capture") or {}).get("folder") or "none") / "screenshot.png"
                if f.exists():
                    pairs.append((s["id"], str(f), tmp / ("%d.jpg" % s["id"])))
            if pairs:
                render({"op": "thumb", "images": [[a, str(b)] for _, a, b in pairs]})
                thumbs = {i: data_uri(b, "image/jpeg") for i, _, b in pairs}
            p = d / (base + "_report.pdf")
            print_pdf(report(case, comp, comps, ss, run, thumbs), p, "%s, generated %s" % (comp["ref"] if comp else case_id, local(store.now())))
            return p
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def xlsx():
        p = d / (base + "_table.xlsx")
        render({"op": "xlsx", "out": str(p), "sheets": tables})
        return p

    def csv_file():
        p = d / (base + "_table.csv")
        p.write_bytes(csv_bytes(FIELDS, tables[0]["rows"]))
        return p

    part("txt", "TXT result file", txt)
    part("pdf", "PDF report", pdf)
    part("xlsx", "Excel table", xlsx)
    part("csv", "CSV table", csv_file)
    part("zip", "ZIP with all evidence", lambda: (package(d / pack, case, comp, comps, ss, [*made, *steps], d), d / pack)[1])
    files = [{"name": p.name, "size": p.stat().st_size, "sha256": store.sha256_file(p)} for p in made]
    if files:
        sums = d / "SHA256SUMS.txt"
        sums.write_text("".join("%s  %s\n" % (f["sha256"], f["name"]) for f in files), encoding="utf-8", newline="\n")
        try:
            sign(sums)
        except RuntimeError as x:
            problems.append("The hash list could not be signed: %s" % x)
        for p in made:
            os.chmod(p, 0o444)
        if (d / pack).exists():  # the ZIP is what is kept and passed on; the single files stay beside it for a quick look
            (d / SINGLE).mkdir()
            for p in made:
                if p.name != pack:
                    p.rename(d / SINGLE / p.name)
    store.audit(case_id, None if store.actor() else run["who"], "outputs_written", {"run": run["id"], "folder": folder, "complaint": comp and comp["ref"], "files": {f["name"]: f["sha256"] for f in files}})
    return folder, files, problems


def output_dir(run):
    if not run or not run["folder"] or not re.fullmatch(r"[\w-]+", run["folder"]):
        raise KeyError("Not found")
    return store.case_dir(run["case_id"]) / "outputs" / run["folder"]


def find(d, name):
    """An output file: beside the hash list, or among the single files."""
    return d / name if (d / name).is_file() else d / SINGLE / name


def verify(run):
    """Compare each output with the signed list, the database and the case log."""
    d = output_dir(run)
    try:
        good = json.loads(pipeline.worker("seal", stdin=json.dumps({"op": "check_signature", "keys": str(config.KEYS), "path": str(d / "SHA256SUMS.txt")})).stdout).get("valid", False)
    except ValueError:
        good = False
    listed = dict(reversed(l.split("  ", 1)) for l in (d / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()) if (d / "SHA256SUMS.txt").exists() else {}
    out = []
    for f in json.loads(run["outputs"]):
        p = find(d, f["name"])
        now = store.sha256_file(p) if p.exists() else None
        out.append({"name": f["name"], "sha256": f["sha256"], "ok": bool(now) and now == f["sha256"] == listed.get(f["name"]), "state": "Missing" if not now else "Unchanged" if now == f["sha256"] == listed.get(f["name"]) else "Changed"})
    store.audit(run["case_id"], None, "outputs_verified", {"run": run["id"], "signature": good, "changed": [x["name"] for x in out if not x["ok"]]})
    return {"signature": good, "files": out}
