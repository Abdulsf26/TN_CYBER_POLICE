"""Local intelligence database: earlier reports, blacklists, actions, whitelist, and look-alike matching.

Every entry keeps its source, date, reason and the reliability of that source. A match is an indicator, never a verdict.
"""
import csv
import io
import re
import unicodedata
import urllib.request
from collections import defaultdict
from urllib.parse import urlsplit

from . import correlate, knowledge, rules, store, tuning

STATUS = {"blacklisted": "Blacklisted", "reported": "Previously Reported", "suspected": "Previously Reported", "monitoring": "Under Monitoring",
          "actioned": "Previously Actioned", "whitelisted": "Whitelisted or Benign"}
TYPES = {"domain", "url", "ip", "phone", "email", "upi", "bank_account", "social", "crypto_wallet", "nameserver", "certificate", "apk", "gstin"}
MEANING = {"confirmed": "blacklisted", "reported": "reported", "suspected": "suspected"}
GLYPH = str.maketrans("0134578|", "oleastbl")
PAIRS = (("rn", "m"), ("vv", "w"), ("cl", "d"))
FEEDS = [("OpenPhish community feed", "https://openphish.com/feed.txt", "reported", .8), ("URLhaus (abuse.ch)", "https://urlhaus.abuse.ch/downloads/text_online/", "reported", .9),
         ("Phishing Army blocklist", "https://phishing.army/download/phishing_army_blocklist.txt", "reported", .7), ("HaGeZi fake shops and scams", "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/wildcard/fake-onlydomains.txt", "suspected", .7),
         ("OpenPhish, second address", "https://raw.githubusercontent.com/openphish/public_feed/refs/heads/main/feed.txt", "reported", .8)]


def start():
    if not store.one("SELECT 1 AS x FROM intel_sources"):
        store.run("INSERT INTO intel_sources(name,url,meaning,reliability,enabled) VALUES('Internal records','','reported',1,1)")
    for f in FEEDS:  # listed but off until an administrator confirms their use is authorised
        if not store.one("SELECT 1 AS x FROM intel_sources WHERE name=?", f[0]):
            store.run("INSERT INTO intel_sources(name,url,meaning,reliability,enabled) VALUES(?,?,?,?,0)", *f)


def norm(typ, value):
    v = rules.refang(str(value or "").strip())
    if typ == "domain":
        v = re.sub(r"^(?:\w+://)?(?:www\.)?", "", v.lower()).split("/")[0].split(":")[0].rstrip(".")
        try:
            return v.encode("idna").decode() if not v.isascii() else v
        except UnicodeError:
            return v
    if typ == "url":
        return url_key(v)
    if typ == "phone":
        return rules.phone_norm(v) or re.sub(r"[^\d+]", "", v)
    if typ in ("crypto_wallet",):
        return v if not v.startswith(("0x", "bc1")) else v.lower()
    if typ in ("bank_account",):
        return re.sub(r"\D", "", v)
    return v.lower()


def url_key(u):
    """One spelling for the same address: lower-case host, no fragment, no default port, no trailing slash."""
    if not re.match(r"(?i)\w+://", u):
        u = "http://" + u
    try:
        p = urlsplit(u)
        host, port = (p.hostname or "").lower().rstrip("."), p.port
    except ValueError:
        return u.lower()
    if port and port != {"http": 80, "https": 443}.get(p.scheme.lower()):
        host += ":%d" % port
    return "%s://%s%s%s" % (p.scheme.lower(), host, p.path.rstrip("/"), "?" + p.query if p.query else "")


def entry(source_id, typ, value, status, **k):
    v = norm(typ, value)
    if typ not in TYPES or status not in STATUS or not v:
        raise ValueError("%s %r with status %r is not a usable entry." % (typ, value, status))
    host = v if typ == "domain" else urlsplit(v).hostname if typ == "url" else None
    dom = rules.registrable(host) if host and not re.fullmatch(r"[\d.]+", host) else host
    return (source_id, typ, v[:2000], dom, status, *[str(k.get(x) or "")[:500] for x in ("category", "reason", "date", "action", "action_date", "ref")], store.now())


def _insert(rows):
    with store.db() as c:
        before = c.total_changes
        c.executemany("INSERT OR IGNORE INTO intel(source_id,type,value,domain,status,category,reason,date,action,action_date,ref,added) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        return c.total_changes - before


def add(source_id, typ, value, status, **k):
    n = _insert([entry(source_id, typ, value, status, **k)])
    count(source_id)
    return n


def count(source_id):
    store.run("UPDATE intel_sources SET entries=(SELECT COUNT(*) FROM intel WHERE source_id=?), updated=? WHERE id=?", source_id, store.now(), source_id)


def internal():
    return store.one("SELECT id FROM intel_sources WHERE name='Internal records'")["id"]


def load(source_id, data):
    """CSV with a header (type,value,status,...) or a plain list with one address or domain per line."""
    src = store.one("SELECT * FROM intel_sources WHERE id=?", source_id)
    if not src:
        raise KeyError("Not found")
    text, out, bad = data.decode("utf-8-sig", "replace"), [], []
    first = next((l for l in text.splitlines() if l.strip()), "")
    default = MEANING[src["meaning"]]
    if re.search(r"(?i)(?:^|,)\s*\"?(?:value|indicator|domain|url)\"?\s*(?:,|$)", first):
        for i, r in enumerate(csv.DictReader(io.StringIO(text)), 2):
            r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items() if isinstance(v, str) or v is None}
            v = r.get("value") or r.get("indicator") or r.get("url") or r.get("domain")
            t = r.get("type") or ("url" if r.get("url") else "domain" if r.get("domain") or "://" not in (v or "") else "url")
            try:
                out.append(entry(source_id, t.lower(), v, (r.get("status") or default).lower(), **{k: r.get(k) for k in ("category", "reason", "date", "action", "action_date", "ref")}))
            except ValueError as e:
                bad.append("line %d: %s" % (i, e))
    else:
        for i, line in enumerate(text.splitlines(), 1):
            v = re.split(r"[\s,;]+", re.sub(r"^(?:127\.0\.0\.1|0\.0\.0\.0)\s+", "", line.strip()))[0]
            if not v or v.startswith("#"):
                continue
            host = urlsplit(v if "://" in v else "http://" + v).hostname if re.fullmatch(r"\S+", v) else None
            if not host or "." not in host:
                bad.append("line %d is not an address or domain" % i)
                continue
            out.append(entry(source_id, "url" if "://" in v and len(urlsplit(v).path) > 1 else "domain", v, default, date=store.now()[:10]))
    if not out:
        raise ValueError("No usable entries. " + "; ".join(bad[:3]))
    n = _insert(out)
    count(source_id)
    store.system_log("intelligence_loaded", {"source": src["name"], "new": n, "read": len(out), "rejected": len(bad)})
    return {"new": n, "read": len(out), "rejected": len(bad), "problems": bad[:10]}


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith("https://"):
            raise ValueError("The feed redirects to an address without https.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def refresh(source_id):
    src = store.one("SELECT * FROM intel_sources WHERE id=?", source_id)
    if not src or not src["url"]:
        raise ValueError("This source has no address. Load a file instead.")
    if not src["enabled"]:
        raise ValueError("Switch the source on first.")
    try:
        def fetch():
            with urllib.request.build_opener(_HttpsOnly()).open(urllib.request.Request(src["url"], headers={"User-Agent": "patrol"}), timeout=60) as r:
                return r.read(50_000_000)
        res = load(source_id, tuning.again("feeds", fetch, lambda e: e.code in (429, 500, 502, 503, 504) if hasattr(e, "code") else isinstance(e, OSError)))
        store.update("intel_sources", source_id, error=None)
        return res
    except Exception as e:
        store.update("intel_sources", source_id, error=str(e)[:300])
        raise ValueError("%s could not be updated: %s" % (src["name"], e))


def save_source(b):
    name, url = str(b.get("name") or "").strip(), str(b.get("url") or "").strip()
    try:
        rel = float(b.get("reliability"))
    except (TypeError, ValueError):
        rel = -1
    if not name or b.get("meaning") not in MEANING or not 0 <= rel <= 1:
        raise ValueError("A source needs a name, a meaning, and a reliability between 0 and 1.")
    if url and not url.startswith("https://"):
        raise ValueError("A feed address must start with https://")
    if store.one("SELECT 1 AS x FROM intel_sources WHERE name=?", name):
        raise ValueError("A source with this name exists.")
    sid = store.run("INSERT INTO intel_sources(name,url,meaning,reliability,enabled) VALUES(?,?,?,?,1)", name[:80], url, b["meaning"], rel)
    store.system_log("intelligence_source_added", {"name": name, "url": url, "meaning": b["meaning"], "reliability": rel})
    return sid


# ---- look-alike names ----

def label(domain):
    p = rules.registrable(domain).split(".")[0]
    if p.startswith("xn--"):
        try:
            p = p.encode().decode("idna")
        except UnicodeError:
            pass
    return "".join(c for c in unicodedata.normalize("NFKD", p) if not unicodedata.combining(c))


def skeleton(s):
    s = s.translate(str.maketrans("аеорсухіѕԁ", "aeopcyxisd")).translate(GLYPH)
    for a, b in PAIRS:
        s = s.replace(a, b)
    return s


def distance(a, b, limit=2):
    """Edits between two names (insert, delete, replace, swap); stops early above the limit."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev2, prev = None, list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
            if prev2 and i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        if min(cur) > limit:
            return limit + 1
        prev2, prev = prev, cur
    return prev[-1]


def compare(domain, other):
    """How `domain` imitates `other`: tld, characters, typo, contains, or None."""
    a, b = rules.registrable(domain), rules.registrable(other)
    if a == b:
        return None
    x, y = label(a).replace("-", ""), label(b).replace("-", "")
    if x == y:
        return "TLD variation"
    sx, sy = skeleton(x), skeleton(y)
    if sx == sy:
        return "Look-alike characters"
    n = min(len(x), len(y))
    if n >= 5 and distance(sx, sy, 2) <= (1 if n < 9 else 2):
        return "Typographical variation"
    parts = re.split(r"[-_]", label(a))
    if len(y) >= 3 and (y in parts or skeleton(y) in map(skeleton, parts)) or len(y) >= 6 and sy in sx:
        return "Contains the name"
    return None


def trusted(domain):
    k = knowledge.get()
    reg = rules.registrable(domain)
    if any(domain == s or domain.endswith("." + s) for s in k["trusted_suffixes"]):
        return "domain under .%s" % next(s for s in k["trusted_suffixes"] if domain == s or domain.endswith("." + s))
    for b in k["brands"]:
        if any(domain == d or domain.endswith("." + d) for d in b["domains"]):
            return "official domain of " + b["name"]
    if reg in k["trusted_domains"]:
        return "in the trusted list"
    return None


def shared_platform(domain):
    """Anyone can publish there, so trust in the domain says nothing about one page or account on it."""
    reg = rules.registrable(domain)
    return reg in rules.SOCIAL or any(domain == d or domain.endswith("." + d) for d in knowledge.get().get("shared_platforms", []))


def lookalikes(domain):
    """Brands and known domains this name imitates."""
    out = []
    if trusted(domain):
        return out
    k = knowledge.get()
    host = (domain or "").lower().rstrip(".")
    reg = rules.registrable(host)
    tenants = []
    platform = next((d for d in k.get("shared_platforms", []) if host == d or host.endswith("." + d)), None)
    # On shared hosts the registrable domain names the provider, not the person
    # publishing the page. Compare the tenant labels too (e.g. twiter.netlify.app).
    if platform and host != platform:
        tenants = [word for label_part in host[:-(len(platform) + 1)].split(".")
                   for word in re.split(r"[-_]", label_part) if word]
    for b in k["brands"]:
        for d in b["domains"]:
            # Do not confuse the hosting provider's own name with the tenant's brand.
            how = None if platform else compare(domain, d)
            if not how:
                official_label = label(d).replace("-", "").lower()
                for tenant in tenants:
                    tenant_label = tenant.replace("-", "").lower()
                    if tenant_label == official_label and len(official_label) >= 3:
                        how = "Brand name in shared-host address"
                    elif len(tenant_label) >= 3:
                        how = compare(tenant_label + ".com", d)
                        if how:
                            how = "Shared-host subdomain: " + how
                    if how:
                        break
            if how:
                out.append({"of": d, "name": b["name"], "how": how, "kind": "brand"})
                break
    x = label(domain)
    seen = {rules.registrable(domain)}
    for r in store.rows("SELECT DISTINCT i.domain, i.status FROM intel i JOIN intel_sources s ON s.id=i.source_id WHERE i.domain IS NOT NULL AND s.enabled=1 "
                        "AND length(i.domain) BETWEEN ? AND ? LIMIT 200000", max(3, len(domain) - 14), len(domain) + 14):
        d = r["domain"]
        if d in seen or not d or re.fullmatch(r"[\d.]+", d) or not x:
            continue
        how = compare(domain, d)
        if how and (how != "Contains the name" or len(label(d)) >= 6):
            seen.add(d)
            out.append({"of": d, "name": d, "how": how, "kind": "whitelisted" if r["status"] == "whitelisted" else "known"})
    return out[:30]


# ---- assessment ----

def find(typ, value):
    return store.rows("SELECT i.*, s.name AS source, s.reliability, s.meaning FROM intel i JOIN intel_sources s ON s.id=i.source_id "
                      "WHERE i.type=? AND i.value=? AND s.enabled=1", typ, norm(typ, value))


def _public(e):
    return {k: e[k] for k in ("type", "value", "status", "category", "reason", "date", "action", "action_date", "ref", "source", "reliability")}


def assess(case_id, url, domain, complaint_ids=(), idents=()):
    """Compare one website and its identifiers with everything known locally."""
    reg, key = rules.registrable(domain), norm("url", url)
    hits = store.rows("SELECT i.*, s.name AS source, s.reliability, s.meaning FROM intel i JOIN intel_sources s ON s.id=i.source_id WHERE s.enabled=1 AND i.type IN ('domain','url') AND i.domain=?", reg)
    exact = [h for h in hits if h["type"] == "url" and h["value"] == key or h["type"] == "domain" and (domain == h["value"] or domain.endswith("." + h["value"]))]
    # An address on a shared platform says nothing about other addresses there.
    same = [h for h in hits if h not in exact and h["type"] == "url" and h["status"] != "whitelisted" and reg not in rules.SOCIAL and not trusted(domain)]
    marks = ",".join("?" * len(complaint_ids)) or "NULL"
    # Same domain, but on platforms only the same address counts as "the same website".
    platform = reg in rules.SOCIAL or bool(trusted(domain))
    where = "s.url=?" if platform else "s.domain=?"
    earlier = store.rows("SELECT DISTINCT c.id, c.ref, c.case_id, c.date, k.title FROM complaints c JOIN site_complaints x ON x.complaint_id=c.id JOIN sites s ON s.id=x.site_id "
                         "JOIN cases k ON k.id=c.case_id WHERE %s AND c.id NOT IN (%s) ORDER BY c.id LIMIT 100" % (where, marks), key if platform else reg, *complaint_ids)
    own = {c["ref"] for i in complaint_ids for c in store.rows("SELECT ref FROM complaints WHERE id=?", i)}
    earlier = [c for c in earlier if c["ref"] not in own]  # the same complaint imported twice is one complaint
    good = trusted(domain)
    known = {h["status"] for h in exact} | {h["status"] for h in same}
    if "whitelisted" in {h["status"] for h in exact} or good and not shared_platform(domain) and not known & {"blacklisted", "actioned"}:
        status = "Whitelisted or Benign"
    else:
        status = next((STATUS[s] for s in ("blacklisted", "actioned", "monitoring", "reported", "suspected") if s in known), None)
        if not status and store.one("SELECT 1 AS x FROM watches w JOIN sites s ON s.id=w.site_id WHERE %s AND w.state='started' LIMIT 1" % where, key if platform else reg):
            status = "Under Monitoring"
        status = status or ("Previously Reported" if earlier else "New")
    lists = store.rows("SELECT name, updated, entries, reliability FROM intel_sources WHERE enabled=1 AND entries>0")
    black = [h for h in exact + same if h["status"] in ("blacklisted", "reported", "suspected")]
    order = {"blacklisted": 0, "reported": 1, "suspected": 2}
    black.sort(key=lambda h: (order[h["status"]], -h["reliability"]))
    verdict = {"blacklisted": "Confirmed Blacklisted", "reported": "Reported", "suspected": "Suspected"}[black[0]["status"]] if black else "Not Found" if lists else "Unknown"
    alike = lookalikes(domain)
    related = {a["of"]: a["how"] for a in alike if a["kind"] == "known"}
    repeated = []
    for t, v in idents:
        intel_hits = find(t, v)
        others = set()
        for o in store.rows("SELECT e.case_id, k.title, c.id AS cid, c.ref, j.url AS job_url FROM entities e JOIN cases k ON k.id=e.case_id LEFT JOIN complaints c ON c.source_id=e.source_id AND c.tbl=e.tbl AND c.row=e.row "
                            "LEFT JOIN jobs j ON j.source_id=e.source_id WHERE e.type=? AND e.value=? AND e.role<>'complainant' LIMIT 500", t, v) if v not in correlate.COMMON else []:
            if o["cid"]:
                if o["cid"] not in complaint_ids and o["ref"] not in own:
                    others.add(o["ref"] or o["title"])
            elif o["job_url"]:  # a captured page: the same website seen again is not a second use
                d = rules.registrable(urlsplit(o["job_url"]).hostname or "")
                if d and d != reg:
                    others.add("page of " + d)
            elif o["case_id"] != case_id:
                others.add(o["title"])
        if intel_hits or others:
            repeated.append({"type": t, "value": v, "intel": [_public(h) for h in intel_hits if h["status"] != "whitelisted"], "elsewhere": sorted(others)[:20]})
    return {"status": status, "trusted": good, "blacklist": verdict, "blacklist_hits": [_public(h) for h in black], "lists_checked": lists,
            "previous": [_public(h) for h in exact + same], "earlier_complaints": earlier, "actions": [_public(h) for h in exact + same if h["action"] or h["status"] == "actioned"],
            "lookalikes": alike, "related_blacklisted": related, "repeated": [r for r in repeated if r["intel"] or r["elsewhere"]], "checked": store.now()}


def similar_sites():
    """Union of every site with a human-confirmed or listed fraud status, by registrable domain."""
    out = defaultdict(set)
    for r in store.rows("SELECT i.domain, i.status FROM intel i JOIN intel_sources s ON s.id=i.source_id WHERE s.enabled=1 AND i.domain IS NOT NULL AND i.status IN ('blacklisted','actioned','reported')"):
        out[r["domain"]].add(r["status"])
    return out
