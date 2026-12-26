"""Reference websites: passive DNS, certificate logs, scan archives and blacklists that are asked about a domain, IP address,
nameserver or public registrant.

Only those four kinds of value ever leave this computer, never anything from a complaint. Sources without a key are on from the
start; an administrator can switch each of them off. Each has its own limiter, answers are kept for a week, and "not asked" is never shown as "nothing found".
"""
import base64
import hashlib
import json
import re
import subprocess
import threading
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlencode, urlsplit

from . import config, intel, knowledge, net, profile, rules, secrets_file, store, tuning
from .net import Failed

SCHEMA = """
CREATE TABLE IF NOT EXISTS ref_sources(id TEXT PRIMARY KEY, name TEXT, site TEXT, enabled INTEGER DEFAULT 0, spec TEXT, error TEXT, fix TEXT, last_ok TEXT, pause TEXT, added TEXT);
CREATE TABLE IF NOT EXISTS ref_answers(id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT, kind TEXT, value TEXT, time TEXT, state TEXT, found TEXT, note TEXT, sha256 TEXT, UNIQUE(source,kind,value));
CREATE INDEX IF NOT EXISTS ix_refa ON ref_answers(kind,value);
"""
KEEP = timedelta(days=7)
KINDS = {"domain": "domains", "ip": "IP addresses", "net": "IP addresses", "ns": "nameservers", "reg": "registrants"}
# many unrelated websites live under these names, so the full host is asked instead
PLATFORMS = set("pages.dev workers.dev github.io gitlab.io netlify.app vercel.app web.app firebaseapp.com herokuapp.com blogspot.com wordpress.com wixsite.com weebly.com weeblysite.com square.site myshopify.com godaddysites.com webflow.io framer.website framer.app "
                "glitch.me replit.app repl.co onrender.com surge.sh ngrok.io ngrok-free.app trycloudflare.com azurewebsites.net cloudfront.net amazonaws.com appspot.com r2.dev duckdns.org sites.google.com carrd.co typeform.com 000webhostapp.com".split())
PRIVACY = re.compile(r"(?i)privacy|redact|proxy|protect|whoisguard|withheld|not disclosed|gdpr|identity|data protected|domains by|private")
_q, _threads, _lock = {}, {}, threading.RLock()


# ---- small readers ----

def J(b):
    try:
        return json.loads(b)
    except ValueError:
        raise Failed("The answer was not in the expected form.", "Try again later. If it stays, the website changed its format: switch it off.")


def day(v):
    """Any date form to YYYY-MM-DD."""
    if v in (None, "", 0, "0"):
        return ""
    try:
        if isinstance(v, (int, float)) or re.fullmatch(r"\d{9,13}(?:\.\d+)?", str(v)):
            n = float(v)
            return datetime.fromtimestamp(n / 1000 if n > 1e11 else n, timezone.utc).strftime("%Y-%m-%d")
    except (ValueError, OverflowError, OSError):
        return ""
    m = re.match(r"((?:19|20)\d\d)-(\d\d)-(\d\d)", str(v))
    return m[0] if m else ""


def name(v):
    v = str(v or "").lower().strip().rstrip(".").removeprefix("*.")
    return v if rules.looks_like_domain(v) else ""


def is_ip(v):
    try:
        return net.is_public(str(v))
    except ValueError:
        return False


def F(k, **x):
    return {"k": k, **{a: b for a, b in x.items() if b not in (None, "", [])}}


def pdns(rows):
    """[(name, type, data, first, last)] to findings; the usual shape of a passive DNS answer."""
    out = []
    for n, t, d, a, b in rows:
        t, n = str(t).upper(), name(n)
        if n and t in ("A", "AAAA") and is_ip(d):
            out.append(F("ip", d=n, ip=str(d).lower(), first=day(a), last=day(b)))
        elif n and t == "NS" and name(d):
            out.append(F("nsh", d=n, ns=name(d), first=day(a), last=day(b)))
    return out


def ndjson(b):
    return [J(l) for l in b.decode("utf-8", "replace").splitlines() if l.strip().startswith("{")]


def cof(b, *_):
    return pdns([(r.get("rrname"), r.get("rrtype"), x, r.get("time_first"), r.get("time_last")) for r in ndjson(b) for x in (r["rrdata"] if isinstance(r.get("rrdata"), list) else [r.get("rrdata")])])


def cert(names, issuer, a, b, cid):
    names = sorted({n for n in map(name, names) if n})
    return F("cert", names=names[:100], many=len({rules.registrable(n) for n in names}) > 20 or None, issuer=issuer, first=day(a), last=day(b), id=cid)


# ---- the readers of each website: (body, asked value) -> findings ----

def vt_domain(b, v):
    a = J(b)["data"]["attributes"]
    s = a.get("last_analysis_stats") or {}
    n = s.get("malicious", 0) + s.get("suspicious", 0)
    out = [F("verdict", d=v, bad=n > 0, text="%d of %d engines call it malicious or suspicious" % (n, sum(s.values())))] if s else []
    c = a.get("last_https_certificate") or {}
    if c:
        val = c.get("validity") or {}
        out.append(cert((c.get("extensions") or {}).get("subject_alternative_name") or [v], (c.get("issuer") or {}).get("O"), str(val.get("not_before", "")), str(val.get("not_after", "")), c.get("thumbprint_sha256")))
    return out


def vt_certs(b, v):
    out = []
    for x in J(b).get("data", []):
        a = x["attributes"]
        val = a.get("validity") or {}
        out.append(cert((a.get("extensions") or {}).get("subject_alternative_name") or [(a.get("subject") or {}).get("CN")], (a.get("issuer") or {}).get("O"), str(val.get("not_before", "")), str(val.get("not_after", "")), a.get("thumbprint_sha256") or x.get("id")))
    return out


def vt_res(b, v):
    return [F("ip", d=name(a.get("host_name")), ip=a.get("ip_address"), last=day(a.get("date"))) for a in (x["attributes"] for x in J(b).get("data", [])) if name(a.get("host_name")) and is_ip(a.get("ip_address"))]


def crtsh(b, v):
    seen = {}
    for x in J(b):
        seen.setdefault(x["serial_number"], cert([*x["name_value"].split("\n"), x.get("common_name") or ""], (re.search(r'O="?([^",]+)', x.get("issuer_name") or "") or [0, ""])[1], x.get("not_before"), x.get("not_after"), "serial " + x["serial_number"]))
    return list(seen.values())[:300]


def crtsh_db(v):
    """crt.sh offers its records a second way, a public read-only database. It often answers while the website is overloaded."""
    code = ("import json,sys,pg8000.dbapi as p\nc=p.connect(user='guest',password='',host='crt.sh',port=5432,database='certwatch',timeout=50)\nc.autocommit=True\nk=c.cursor()\n"
            "k.execute(\"SELECT array_agg(DISTINCT ci.NAME_VALUE), ca.NAME, x509_notBefore(ci.CERTIFICATE), x509_notAfter(ci.CERTIFICATE), encode(x509_serialNumber(ci.CERTIFICATE),'hex') FROM (SELECT * FROM certificate_and_identities cai \"\n"
            " \"WHERE plainto_tsquery('certwatch', '%s') @@ identities(cai.CERTIFICATE) LIMIT 2000) ci JOIN ca ON ca.ID=ci.ISSUER_CA_ID GROUP BY 2,3,4,5 ORDER BY 3 DESC LIMIT 300\" % sys.argv[1])\n"
            "print(json.dumps([[a,b,str(d),str(e),s] for a,b,d,e,s in k.fetchall()]))")
    if not re.fullmatch(r"[a-z0-9.-]{3,253}", v):  # it is written into the question, so nothing but a plain name may pass
        return None
    try:
        r = subprocess.run([config.worker_python(), "-c", code, v], env=config.worker_env(), capture_output=True, timeout=75)
        rows = json.loads(r.stdout) if r.returncode == 0 else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        rows = None
    if rows is None:
        return None
    return [cert(names, (re.search(r'O="?([^",]+)', ca or "") or [0, ""])[1], a, b, "serial " + s) for names, ca, a, b, s in rows], r.stdout


def lines_sub(b, v):
    return [F("sub", d=n) for n in dict.fromkeys(map(name, J(b))) if n and n != v and n.endswith("." + v)][:300]


def thc(b, v):
    return [F("sub", d=n, last=day(x.get("last_seen_on"))) for x in J(b).get("domains", []) if (n := name(x["domain"])) and n != v and n.endswith("." + v)][:300]


def ripe_net(b, v):
    d = J(b)["data"]
    return [F("fact", text="Network %s, AS%s" % (d["prefix"], ", AS".join(map(str, d["asns"]))))] if d.get("prefix") else []


def ripe_abuse(b, v):
    return [F("fact", text="Abuse contact: " + ", ".join(c))] if (c := J(b)["data"].get("abuse_contacts")) else []


def place(b, v):
    d = J(b)
    c = d.get("connection") or {}
    return [F("fact", text="Server place: %s. Company: %s" % (", ".join(filter(None, (d.get("city"), d.get("region"), d.get("country")))), c.get("org") or c.get("isp") or "unknown"))] if d.get("success") else []


def spotter(b, v):
    return [cert(x["dns_names"], x["issuer"].get("friendly_name"), x["not_before"], x["not_after"], x["cert_sha256"]) for x in J(b)][:300]


def mnemonic(b, v):
    return pdns([(r["query"], r["rrtype"], r["answer"], r.get("firstSeenTimestamp") or r.get("createdTimestamp"), r.get("lastSeenTimestamp") or r.get("lastUpdatedTimestamp")) for r in J(b).get("data", [])])


def robtex_ip(b, v):
    d = J(b)
    if d.get("status") == "ratelimited":
        raise Failed("The hourly limit is used up.", "Nothing to do: it is asked again later.")
    return [F("ip", d=name(x.get("o")), ip=v, last=day(x.get("t"))) for k in ("act", "pas") for x in d.get(k, []) if name(x.get("o"))]


def otx(b, v):
    return pdns([(r.get("hostname"), r.get("record_type"), r.get("address"), r.get("first"), r.get("last")) for r in J(b).get("passive_dns", [])])


def urlscan(b, v):
    out = []
    for r in J(b).get("results", []):
        p, t = r.get("page") or {}, r.get("task") or {}
        d, asked, when = name(p.get("domain")), name(t.get("domain")), day(t.get("time"))
        if d and is_ip(p.get("ip")):
            out.append(F("ip", d=d, ip=p["ip"], first=when, last=when))
        if is_ip(v) or not d:
            continue
        mine = lambda x: x == v or x.endswith("." + v)
        if asked and rules.registrable(asked) != rules.registrable(d) and (mine(asked) or mine(d)):
            out.append(F("redirect", d=d if mine(asked) else asked, way="to" if mine(asked) else "from", first=when, last=when, url=r.get("result")))
        elif not mine(d):
            out.append(F("link", d=d, first=when, last=when, url=r.get("result")))
        if mine(d) and "phishing" in " ".join(t.get("tags") or []).lower():
            out.append(F("verdict", d=v, bad=True, text="A public scan of %s is tagged phishing" % when))
    return out


def urlhaus(b, v):
    d = J(b)
    if d.get("query_status") != "ok":
        return []
    lists = ["%s: %s" % (k.replace("_", " "), str(x).replace("_", " ")) for k, x in (d.get("blacklists") or {}).items() if x and x != "not listed"]
    out = [F("verdict", d=v, bad=True, text="Listed with %s malware address(es) since %s%s" % (d.get("url_count"), day(d.get("firstseen")), ". " + "; ".join(lists) if lists else ""))]
    return out + ([F("ip", d=h, ip=v, last=day(u.get("date_added"))) for u in d.get("urls", []) if (h := name(urlsplit(u.get("url", "")).hostname))] if is_ip(v) else [])


def threatfox(b, v):
    d = J(b)
    return [F("verdict", d=v, bad=True, text="%s, %s (confidence %s%%, seen %s)" % (x.get("threat_type_desc") or x.get("threat_type"), x.get("malware_printable"), x.get("confidence_level"), day(x.get("first_seen")))) for x in d["data"][:5]] if d.get("query_status") == "ok" and isinstance(d.get("data"), list) else []


def internetdb(b, v):
    d = J(b)
    return [F("ip", d=n, ip=v) for n in map(name, d.get("hostnames", [])) if n] + ([F("fact", d=v, text="Open ports " + ", ".join(map(str, d["ports"][:20])))] if d.get("ports") else [])


def phishstats(b, v):
    out = []
    for r in J(b):
        d = name(r.get("host"))
        if d and is_ip(r.get("ip")):
            out.append(F("ip", d=d, ip=r["ip"], first=day(r.get("date")), last=day(r.get("date_update") or r.get("date"))))
        if d and not is_ip(v):
            out.append(F("verdict", d=v, bad=True, text="Listed as phishing on %s: %s" % (day(r.get("date")), str(r.get("title") or "")[:80])))
        if r.get("redirect_url") and name(urlsplit(r["redirect_url"]).hostname) and name(urlsplit(r["redirect_url"]).hostname) != d:
            out.append(F("redirect", d=name(urlsplit(r["redirect_url"]).hostname), way="to", last=day(r.get("date"))))
    return out


def ht_lines(b, v):
    t = b.decode("utf-8", "replace").strip()
    if re.search(r"(?i)api count exceeded|quota", t):
        raise Failed("The free daily limit of this internet connection is used up.", "Nothing to do: it is asked again tomorrow. A key raises the limit.")
    if re.match(r"(?i)error|no (?:dns|records)|<", t):
        return []
    return [n for n in map(name, t.splitlines()) if n][:500]


def viewdns(b, v):
    d = J(b)
    r = d.get("response") or {}
    return [(name(x.get("name") or x.get("domain")), day(x.get("last_resolved") or x.get("created_date")), x) for x in r.get("domains") or r.get("matches") or [] if name(x.get("name") or x.get("domain"))]


def viewdns_hist(b, v):
    return [F("ip", d=v, ip=x["ip"], last=day(x.get("lastseen"))) for x in (J(b).get("response") or {}).get("records") or [] if is_ip(x.get("ip"))]


def whoxy(b, v):
    d = J(b)
    if d.get("status") == 0:
        raise Failed("Whoxy refused: %s." % d.get("status_reason"), "Check the key and the remaining balance in your Whoxy account.")
    return [F("reg", d=name(x.get("domain_name")), who=v, first=day(x.get("create_date")), registrar=(x.get("domain_registrar") or {}).get("registrar_name")) for x in d.get("search_result") or [] if name(x.get("domain_name"))]


def under(b, v):
    """Every name below the domain, in whatever form the website writes its answer."""
    t = b.decode("utf-8", "replace").lower()
    return [F("sub", d=n) for n in dict.fromkeys(map(name, re.findall(r"(?:[a-z0-9_-]{1,63}\.)+" + re.escape(v) + r"(?![a-z0-9.-])", t))) if n and n != v and n.endswith("." + v)][:500]


def old_urls(b, v):
    """Addresses an archive has kept: the host names among them, and the pages worth knowing."""
    seen, out = {}, []
    for l in b.decode("utf-8", "replace").splitlines():
        m = re.search(r'(https?://[^\s"]+)', l)
        t = re.search(r"\b((?:19|20)\d\d)(\d\d)(\d\d)\d{6}\b", l)
        h = name(urlsplit(m[1]).hostname) if m else ""
        if h != v and not h.endswith("." + v) or m[1][:300] in seen:
            continue
        seen[m[1][:300]] = 1
        if h not in (v, "www." + v):
            out.append(F("sub", d=h, last="-".join(t.groups()) if t else ""))
        if len(seen) <= 150:
            out.append(F("url", d=h, url=m[1][:300], last="-".join(t.groups()) if t else ""))
    return list({json.dumps([f["k"], f.get("d") if f["k"] == "sub" else f["url"]]): f for f in out}.values())


def blocked(who):
    """A name service that refuses names it knows as dangerous answers with 0.0.0.0."""
    def read(b, v):
        d = J(b)
        bad = any(a.get("data") in ("0.0.0.0", "::") for a in d.get("Answer") or [])
        return [F("verdict", d=v, bad=True, text="%s blocks this name as dangerous" % who)] if bad else [F("verdict", d=v, text="%s does not block this name" % who)] if d.get("Status") == 0 else []
    return read


def sinking(b, v):
    return [F("verdict", d=v, bad=True, text="Listed as a phishing domain")] if J(b) is True else [F("verdict", d=v, text="Not in the phishing list")]


def dns_all(b, v):
    r = J(b).get("records") or {}
    say4 = {"MX": "exchange", "NS": "nameserver", "CNAME": "address"}
    return [F("ip", d=v, ip=a["address"]) for a in r.get("A") or [] if is_ip(a.get("address"))] + [F("nsh", d=v, ns=name(a.get("nameserver"))) for a in r.get("NS") or [] if name(a.get("nameserver"))] + \
        [F("fact", d=v, text="Mail server %s" % a.get(say4["MX"])) for a in (r.get("MX") or [])[:5]] + [F("fact", d=v, text="TXT record: %s" % str(a)[:160]) for a in (r.get("TXT") or [])[:12]]


def owner_ip(b, v):
    d = J(b)
    where = ", ".join(str(d[k]) for k in ("city", "region", "country") if d.get(k))
    who = ", ".join(str(d[k]) for k in ("company", "org", "asn") if isinstance(d.get(k), str))
    return [F("fact", text=t) for t in ("Server place: " + where if where else "", "Network: " + who if who else "", "Reverse name: %s" % d["hostname"] if d.get("hostname") else "") if t] + \
        [F("verdict", bad=True, text="Marked as " + k) for k, x in (("a Tor exit", "is_tor"), ("a VPN", "is_vpn"), ("a proxy", "is_proxy"), ("an abuser", "is_abuser")) if d.get(x) is True]


def noise(b, v):
    d = J(b)
    c = d.get("classification")
    return [F("verdict", bad=c == "malicious", text="Seen scanning the internet, rated %s, last on %s" % (c, d.get("last_seen")))] if d.get("noise") else [F("fact", text="Known service: %s" % d.get("name"))] if d.get("riot") else []


def spam_ip(b, v):
    d = J(b).get("ip") or {}
    return [F("verdict", bad=True, text="Reported %s times for spam, last on %s" % (d.get("frequency"), day(d.get("lastseen"))))] if d.get("appears") else []


def rank(b, v):
    r = J(b).get("ranks") or []
    return [F("fact", d=v, text="Place %s of the most visited websites (%s). A high place speaks against a new fraud website" % (r[0]["rank"], r[0]["date"]))] if r else [F("fact", d=v, text="Not among the million most visited websites")]


# ---- the list. asks: kind -> [(address or function(value) -> (address, post body, headers), reader)] ----

def post(url, form=None, js=None):
    def make(v):
        if js:
            return url, json.dumps(js(v)).encode(), {"Content-Type": "application/json"}
        return url, urlencode(form(v)).encode(), {"Content-Type": "application/x-www-form-urlencoded"}
    return make


HT, VD, VT = "https://api.hackertarget.com/", "https://api.viewdns.info/", "https://www.virustotal.com/api/v3/"
OTX, PS = "https://otx.alienvault.com/api/v1/indicators/", "https://api.phishstats.info/api/phishing?_size=60&_sort=-id&_where="
SOURCES = {
    "crtname": dict(name="crt.name", site="https://crt.name", gives="Host names from all certificate logs", key=None, gap=4, day=60, limit="100 questions a day", asks={"domain": [("https://crt.name/v1/search?q={q}", under)]}),
    "anubis": dict(name="AnubisDB", site="https://anubisdb.com", gives="Host names other researchers collected", key=None, gap=2, day=400, limit="Free", asks={"domain": [("https://anubisdb.com/anubis/subdomains/{q}", under)]}),
    "myssl": dict(name="MySSL", site="https://myssl.com", gives="Host names from certificate checks, mostly in Asia", key=None, gap=2, day=300, limit="Free", asks={"domain": [("https://myssl.com/api/v1/discover_sub_domain?domain={q}", under)]}),
    "wayback": dict(name="Internet Archive", site="https://web.archive.org", gives="Earlier pages and host names of a website", key=None, gap=5, day=300, wait=45, limit="Free, sometimes slow",
        asks={"domain": [("https://web.archive.org/cdx/search/cdx?url={q}&matchType=domain&fl=original,timestamp&collapse=urlkey&limit=600", old_urls)]}),
    "arquivo": dict(name="Arquivo.pt", site="https://arquivo.pt", gives="Earlier pages from a second web archive", key=None, gap=3, day=300, wait=30, limit="Free", asks={"domain": [("https://arquivo.pt/wayback/cdx?url={q}&matchType=domain&output=json&limit=300", old_urls)]}),
    "networkcalc": dict(name="NetworkCalc DNS", site="https://networkcalc.com", gives="All DNS records, asked from another country", key=None, gap=2, day=300, limit="Free", asks={"domain": [("https://networkcalc.com/api/dns/lookup/{q}", dns_all)]}),
    "cfsafe": dict(name="Cloudflare security DNS", site="https://one.one.one.one/family/", gives="Whether the name is blocked as malware or phishing", key=None, gap=1, day=3000, limit="Free",
        asks={"domain": [(lambda v: ("https://security.cloudflare-dns.com/dns-query?type=A&name=" + quote(v), None, {"Accept": "application/dns-json"}), blocked("Cloudflare"))]}),
    "adguard": dict(name="AdGuard DNS", site="https://adguard-dns.io", gives="Whether the name is blocked as phishing, malware or advertising", key=None, gap=1, day=3000, limit="Free", asks={"domain": [("https://dns.adguard-dns.com/resolve?type=A&name={q}", blocked("AdGuard"))]}),
    "sinking": dict(name="Sinking Yachts", site="https://phish.sinking.yachts", gives="Whether the domain is a known phishing domain", key=None, gap=1, day=2000, limit="Free", asks={"domain": [("https://phish.sinking.yachts/v2/check/{q}", sinking)]}),
    "tranco": dict(name="Tranco list", site="https://tranco-list.eu", gives="How often a website is visited", key=None, gap=3, day=500, limit="1 question a second", asks={"domain": [("https://tranco-list.eu/api/ranks/domain/{q}", rank)]}),
    "ipapiis": dict(name="ipapi.is", site="https://ipapi.is", gives="Company, place and Tor, VPN or proxy use of an IP address", key=None, gap=1, day=900, limit="1,000 questions a day", asks={"net": [("https://api.ipapi.is/?q={q}", owner_ip)]}),
    "ipinfo": dict(name="IPinfo", site="https://ipinfo.io", gives="Place, network and reverse name of an IP address", key=None, gap=1, day=900, limit="Free at low volume", asks={"net": [("https://ipinfo.io/{q}/json", owner_ip)]}),
    "greynoise": dict(name="GreyNoise", site="https://www.greynoise.io", gives="Whether an IP address attacks the internet", key=None, gap=3, day=40, limit="50 questions a week without a key", asks={"net": [("https://api.greynoise.io/v3/community/{q}", noise)]}),
    "sfspam": dict(name="Stop Forum Spam", site="https://www.stopforumspam.com", gives="Spam reports about an IP address", key=None, gap=1, day=900, limit="Free", asks={"net": [("https://api.stopforumspam.org/api?json&ip={q}", spam_ip)]}),
    "own_lookup": dict(name="Own lookup", site="", local=True, gives="Names on a certificate, reverse names, common subdomains", key=None, gap=0, day=100000, limit="No limit, runs on this computer", asks={"domain": [], "ip": []}),
    "certspotter": dict(name="Cert Spotter", site="https://sslmate.com/certspotter/", gives="Current certificates and the names they share", key="optional", get="https://sslmate.com/account/api_keys", head=("Authorization", "Bearer %s"), gap=6, day=200, limit="About 10 domains an hour without a key",
        asks={"domain": [("https://api.certspotter.com/v1/issuances?domain={q}&include_subdomains=true&expand=dns_names&expand=issuer", spotter)]}),
    "crtsh": dict(name="crt.sh", site="https://crt.sh", gives="All logged certificates, also expired ones", key=None, gap=5, day=1000, wait=45, big=15_000_000, again=True, limit="No fixed limit, often slow or overloaded",
        asks={"domain": [("https://crt.sh/?q={q}&output=json", crtsh)]}),
    "subcenter": dict(name="Subdomain Center", site="https://www.subdomain.center", gives="Other host names under the domain", key=None, gap=3, day=300, limit="Free, 2 questions a minute",
        asks={"domain": [("https://api.subdomain.center/?domain={q}", lines_sub)]}),
    "thc": dict(name="THC ip.thc.org", site="https://ip.thc.org", gives="Host names under the domain with the date last seen", key=None, gap=3, day=300, limit="Free, 250 questions, refilled slowly",
        asks={"domain": [(post("https://ip.thc.org/api/v1/lookup/subdomains", js=lambda v: {"domain": v, "limit": 100}), thc)]}),
    "ripestat": dict(name="RIPEstat", site="https://stat.ripe.net", gives="Network owner and abuse contact of an IP address", key=None, gap=1, day=900, limit="Free, 1,000 questions a day",
        asks={"net": [("https://stat.ripe.net/data/network-info/data.json?resource={q}", ripe_net), ("https://stat.ripe.net/data/abuse-contact-finder/data.json?resource={q}", ripe_abuse)]}),
    "ipwhois": dict(name="ipwho.is", site="https://ipwhois.io", gives="Country, city and company of an IP address", key=None, gap=1, day=300, limit="Free, 10,000 questions a month",
        asks={"net": [("https://ipwho.is/{q}", place)]}),
    "mnemonic": dict(name="Mnemonic passive DNS", site="https://passivedns.mnemonic.no", gives="Earlier IP addresses of a domain, other domains on an IP address", key=None, gap=2, day=900, limit="Free at low volume, mostly European data",
        asks={"domain": [("https://api.mnemonic.no/pdns/v3/{q}?limit=200", mnemonic)], "ip": [("https://api.mnemonic.no/pdns/v3/{q}?limit=500", mnemonic)]}),
    "robtex": dict(name="Robtex", site="https://www.robtex.com", gives="Other domains on an IP address, IP and nameserver history", key=None, gap=3, day=400, limit="Free, limited per hour",
        asks={"domain": [("https://freeapi.robtex.com/pdns/forward/{q}", cof)], "ip": [("https://freeapi.robtex.com/ipquery/{q}", robtex_ip)]}),
    "hackertarget": dict(name="HackerTarget", site="https://hackertarget.com", gives="Domains on the same nameserver or IP address", key="optional", get="https://hackertarget.com/ip-tools/", param="apikey", gap=2, day=40, limit="About 20 to 50 questions a day without a key",
        asks={"ip": [(HT + "reverseiplookup/?q={q}", lambda b, v: [F("ip", d=n, ip=v) for n in ht_lines(b, v)])], "ns": [(HT + "findshareddns/?q={q}", lambda b, v: [F("ns", d=n, ns=v) for n in ht_lines(b, v)])]}),
    "urlscan": dict(name="urlscan.io", site="https://urlscan.io", gives="Pages that redirect to or refer to a domain, sites on an IP address", key="optional", get="https://urlscan.io/user/profile/", head=("API-Key", "%s"), gap=2, day=900, limit="Search only: the app never submits a scan, because scans can be public",
        asks={"domain": [("https://urlscan.io/api/v1/search/?size=60&q=domain:{q}", urlscan)], "ip": [('https://urlscan.io/api/v1/search/?size=60&q=page.ip:"{q}"', urlscan)]}),
    "internetdb": dict(name="Shodan InternetDB", site="https://internetdb.shodan.io", gives="Host names and open ports of an IP address", key=None, gap=1, day=5000, limit="Free for non-commercial use",
        asks={"ip": [("https://internetdb.shodan.io/{q}", internetdb)]}),
    "phishstats": dict(name="PhishStats", site="https://phishstats.info", gives="Phishing reports for a domain, phishing sites on an IP address", key=None, gap=4, day=900, limit="20 questions a minute",
        asks={"domain": [(PS + "(host,eq,{q})", phishstats)], "ip": [(PS + "(ip,eq,{q})", phishstats)]}),
    "virustotal": dict(name="VirusTotal", site="https://www.virustotal.com", gives="Verdicts, IP history, certificates, domains on an IP address", key="needed", get="https://www.virustotal.com/gui/my-apikey", head=("x-apikey", "%s"), gap=16, day=480, limit="4 a minute and 500 a day with the free key, which VirusTotal does not allow for business workflows; ask them for Premium",
        asks={"domain": [(VT + "domains/{q}", vt_domain), (VT + "domains/{q}/resolutions?limit=40", vt_res), (VT + "domains/{q}/historical_ssl_certificates?limit=20", vt_certs)], "ip": [(VT + "ip_addresses/{q}/resolutions?limit=40", vt_res)]}),
    "otx": dict(name="AlienVault OTX", site="https://otx.alienvault.com", gives="Passive DNS with first and last date", key="needed", get="https://otx.alienvault.com/api", head=("X-OTX-API-KEY", "%s"), gap=2, day=5000, limit="Free account",
        asks={"domain": [(OTX + "domain/{q}/passive_dns", otx)], "ip": [(OTX + "IPv4/{q}/passive_dns", otx)]}),
    "urlhaus": dict(name="URLhaus (abuse.ch)", site="https://urlhaus.abuse.ch", gives="Malware addresses on a domain or IP address", key="needed", get="https://auth.abuse.ch/", head=("Auth-Key", "%s"), gap=1, day=2000, limit="Free account",
        asks={k: [(post("https://urlhaus-api.abuse.ch/v1/host/", lambda v: {"host": v}), urlhaus)] for k in ("domain", "ip")}),
    "threatfox": dict(name="ThreatFox (abuse.ch)", site="https://threatfox.abuse.ch", gives="Known malware infrastructure of the last six months", key="needed", get="https://auth.abuse.ch/", head=("Auth-Key", "%s"), gap=1, day=2000, limit="Free account, the same key as URLhaus",
        asks={k: [(post("https://threatfox-api.abuse.ch/api/v1/", js=lambda v: {"query": "search_ioc", "search_term": v, "exact_match": True}), threatfox)] for k in ("domain", "ip")}),
    "circl": dict(name="CIRCL passive DNS", site="https://www.circl.lu/services/passive-dns/", gives="IP and nameserver history", key="needed", get="https://www.circl.lu/services/passive-dns/", head=("Authorization", "basic"), gap=1, day=2000, limit="For vetted incident response and police users; enter user:password as the key",
        asks={k: [("https://www.circl.lu/pdns/query/{q}", cof)] for k in ("domain", "ip")}),
    "viewdns": dict(name="ViewDNS.info", site="https://viewdns.info", gives="Domains with the same IP address, nameserver or registrant, IP history", key="needed", get="https://viewdns.info/api/", param="apikey", gap=2, day=1000, limit="Paid by the number of questions",
        asks={"domain": [(VD + "iphistory/?domain={q}&output=json", viewdns_hist)], "ip": [(VD + "reverseip/?host={q}&output=json", lambda b, v: [F("ip", d=n, ip=v, last=t) for n, t, _ in viewdns(b, v)])],
              "ns": [(VD + "reversens/?ns={q}&output=json", lambda b, v: [F("ns", d=n, ns=v) for n, _, _ in viewdns(b, v)])], "reg": [(VD + "reversewhois/?q={q}&output=json", lambda b, v: [F("reg", d=n, who=v, first=t, registrar=x.get("registrar")) for n, t, x in viewdns(b, v)])]}),
    "whoxy": dict(name="Whoxy", site="https://www.whoxy.com", gives="Other domains of the same public registrant", key="needed", get="https://www.whoxy.com/account/api.php", param="key", gap=2, day=1000, limit="Paid by the number of questions",
        asks={"reg": [(lambda v: ("https://api.whoxy.com/?reverse=whois&%s=%s" % ("email" if "@" in v else "company", quote(v)), None, {}), whoxy)]}),
}


def start():
    with store.db() as c:
        c.executescript(SCHEMA)
    for i, s in SOURCES.items():
        store.run("INSERT OR IGNORE INTO ref_sources(id,name,site,spec,added,enabled) VALUES(?,?,?,'',?,?)", i, s["name"], s["site"], store.now() if not s.get("local") else "2000", int(bool(s.get("local"))))
    if not store.get_setting("refs_free_2"):  # the second set of websites without a key
        new = "crtname anubis myssl wayback arquivo networkcalc cfsafe adguard sinking tranco ipapiis ipinfo greynoise sfspam".split()
        store.run("UPDATE ref_sources SET enabled=1 WHERE id IN (%s)" % ",".join("?" * len(new)), *new)
        store.set_setting("refs_free_2", True)
    if not store.get_setting("refs_free_on"):  # asked for on 23 December 2026: websites without a key answer from the start
        store.run("UPDATE ref_sources SET enabled=1 WHERE id IN (%s)" % ",".join("'%s'" % i for i, s in SOURCES.items() if s["key"] != "needed"))
        store.set_setting("refs_free_on", True)


def built(r):
    """A saved row with its full description; a website added by a person carries its own."""
    if r["id"] in SOURCES:
        return {**SOURCES[r["id"]], "id": r["id"]}
    from . import discover
    sp = json.loads(r["spec"])
    return {**sp, "id": r["id"], "name": r["name"], "site": r["site"], "asks": {k: [(discover.asker(a), discover.reader(a, r["site"]))] for k, a in sp["asks"].items()}}


def public():
    out = []
    today = store.now()[:10]
    used = store.get_setting("ref_used", {})
    for r in store.rows("SELECT * FROM ref_sources ORDER BY added, rowid"):
        s = built(r)
        out.append({"id": r["id"], "name": r["name"], "site": r["site"], "enabled": bool(r["enabled"]), "gives": s["gives"], "asks": [KINDS[k] for k in s["asks"]], "key": s.get("key"), "has_key": secrets_file.has("ref:" + r["id"]), "get": s.get("get"), "limit": s.get("limit"), "own": r["id"] not in SOURCES,
                    "error": r["error"], "fix": r["fix"], "last_ok": r["last_ok"], "pause": r["pause"] if (r["pause"] or "") > store.now() else None, "used": used.get(r["id"], 0) if used.get("day") == today else 0, "day": s.get("day"), "waiting": len(_q.get(r["id"], ()))})
    return out


def row(i):
    r = store.one("SELECT * FROM ref_sources WHERE id=?", i)
    if not r:
        raise KeyError("Not found")
    return r


def switch(i, on):
    r = row(i)
    s = built(r)
    if on and s.get("key") == "needed" and not secrets_file.has("ref:" + i):
        raise ValueError("%s needs a key. Solution: get one at %s, enter it here and switch on again." % (r["name"], s.get("get") or r["site"]))
    store.run("UPDATE ref_sources SET enabled=?, error=NULL, fix=NULL, pause=NULL WHERE id=?", int(on), i)
    if not on:
        with _lock:
            _q.pop(i, None)
    store.system_log("reference_website_" + ("on" if on else "off"), {"website": r["name"]})


def set_key(i, key):
    r = row(i)
    if not built(r).get("key"):
        raise ValueError("%s needs no key." % r["name"])
    key = str(key or "").strip()
    if len(key) > 500 or re.search(r"[\r\n]", key) or not key.isascii():
        raise ValueError("This is not a key. Solution: copy only the key itself, without the text around it.")
    secrets_file.put("ref:" + i, key)
    store.run("UPDATE ref_sources SET error=NULL, fix=NULL, pause=NULL%s WHERE id=?" % ("" if key else ", enabled=CASE WHEN ? THEN 0 ELSE enabled END"), *([] if key else [int(built(r).get("key") == "needed")]), i)
    store.system_log("reference_key_" + ("saved" if key else "removed"), {"website": r["name"]})


def remove(i):
    if i in SOURCES:
        raise ValueError("The websites that come with the app can be switched off, not removed.")
    r = row(i)
    store.run("DELETE FROM ref_answers WHERE source=?", i)
    store.run("DELETE FROM ref_sources WHERE id=?", i)
    secrets_file.put("ref:" + i, "")
    store.system_log("reference_website_removed", {"website": r["name"]})


# ---- asking ----

def refused(s, code, head, body):
    """An HTTP answer that is not a result, in plain words: (error, solution, seconds to pause)."""
    n, text = s["name"], body[:3000].decode("utf-8", "replace")
    if code in (401, 403):
        if re.search(r"(?i)just a moment|captcha|cf-chl|attention required|access denied", text):
            return "%s blocks automatic questions." % n, "Use its official API address with a key, or open the website by hand.", 86400
        if s.get("key") and secrets_file.has("ref:" + s["id"]):
            return "%s refused the key%s." % (n, " for this question (it may need a paid plan)" if code == 403 else ""), "Copy the key again from %s, save it and press Test." % (s.get("get") or s["site"]), 86400
        return "%s asks for a key." % n, "Get one at %s and enter it here." % (s.get("get") or s["site"]), 86400
    if code in (402,):
        return "%s asks for payment." % n, "Check the balance or plan of your account there.", 86400
    if code == 429:
        w = head.get("retry-after", "")
        return "The limit of %s is reached." % n, "Nothing to do: it is asked again later." + (" A key raises the limit." if s.get("key") == "optional" and not secrets_file.has("ref:" + s["id"]) else ""), min(86400, int(w)) if w.isdigit() else 3600
    if code >= 500:
        return "%s is overloaded or down (code %d)." % (n, code), "Nothing to do: it is asked again in the next run.", 120
    return "%s did not accept the question (code %d)." % (n, code), "Press Test. If it stays, the website changed: switch it off.", 0


def ask(s, kind, value):
    """All questions of one website about one value. Returns (findings, sha256 of the raw answers)."""
    if s.get("local"):
        from . import pipeline
        r = pipeline.worker_json("ownlook", [kind, value], timeout=90)["found"]
        return r, hashlib.sha256(json.dumps(r, sort_keys=True).encode()).hexdigest()
    key, found, sha = secrets_file.get("ref:" + s["id"]), [], hashlib.sha256()
    for n, (addr, read) in enumerate(s["asks"][kind]):
        if n:
            time.sleep(s.get("gap", 1))
        url, data, heads = addr(value) if callable(addr) else (addr.replace("{q}", quote(value, safe="")), None, {})
        auth = ()
        if key and s.get("head"):
            h, form = s["head"]
            heads, auth = {**heads, h: "Basic " + base64.b64encode(key.encode()).decode() if form == "basic" else form % key}, (h,)
        elif key and s.get("param"):
            url += ("&" if "?" in url else "?") + s["param"] + "=" + quote(key, safe="")
        def once():
            _count(s["id"])
            r = net.fetch(url, heads, data, timeout=s.get("wait", 25), limit=s.get("big", 4_000_000), auth=auth)
            if r[0] >= 500:
                e = Failed(*refused(s, r[0], r[1], r[2])[:2])
                e.temporary, e.answer = True, r
                raise e
            return r
        if s["id"] == "crtsh" and (got := crtsh_db(value)):  # the database answers more often than the website
            _count(s["id"])
            found += got[0]
            sha.update(got[1])
            continue
        try:
            code, head, body, _ = tuning.again("refs", once, lambda e: getattr(e, "temporary", False))
        except Failed as e:
            if not hasattr(e, "answer"):
                raise
            code, head, body, _ = e.answer
        if code in (400, 404, 422) and s["id"] in SOURCES:  # not known there
            continue
        if code != 200:
            err, fix, pause = refused(s, code, head, body)
            e = Failed(err, fix)
            e.pause, e.code = pause, code
            raise e
        sha.update(body)
        try:
            found += read(body, value)
        except (KeyError, TypeError, AttributeError, IndexError):
            raise Failed("%s answered in a new form." % s["name"], "Press Test. If it stays, the website changed: switch it off or add it again.")
    seen, out = set(), []
    for f in found:
        t = json.dumps(f, sort_keys=True)
        if t not in seen:
            seen.add(t)
            out.append(f)
    return out[:1500], sha.hexdigest()


def _count(i):
    with store.LOCK:
        u = store.get_setting("ref_used", {})
        if u.get("day") != store.now()[:10]:
            u = {"day": store.now()[:10]}
        u[i] = u.get(i, 0) + 1
        store.set_setting("ref_used", u)
        return u[i]


def _later(sec):
    return (datetime.now(timezone.utc) + timedelta(seconds=sec)).isoformat(timespec="seconds")


def _work(i):
    while True:
        with _lock:
            q = _q.get(i)
            if not q:
                _threads.pop(i, None)
                return
            kind, value = q[0]
        r = store.one("SELECT * FROM ref_sources WHERE id=?", i)
        try:
            if not r or not r["enabled"]:
                raise Failed("Switched off.", "")
            s = built(r)
            if (r["pause"] or "") > store.now():
                raise Failed(r["error"] or "Paused.", r["fix"] or "")
            used = store.get_setting("ref_used", {})
            if used.get("day") == store.now()[:10] and used.get(i, 0) >= s.get("day", 500):
                e = Failed("The daily limit of %s is reached." % r["name"], "Nothing to do: it is asked again tomorrow.")
                e.pause = 3600
                raise e
            found, sha = ask(s, kind, value)
            store.run("INSERT OR REPLACE INTO ref_answers(source,kind,value,time,state,found,note,sha256) VALUES(?,?,?,?,'ok',?,'',?)", i, kind, value, store.now(), json.dumps(found, ensure_ascii=False), sha)
            store.run("UPDATE ref_sources SET last_ok=?, error=NULL, fix=NULL, pause=NULL WHERE id=?", store.now(), i)
        except Exception as e:
            err, fix = getattr(e, "error", None) or "Internal: " + repr(e)[:200], getattr(e, "fix", "")
            if not store.one("SELECT 1 AS x FROM ref_answers WHERE source=? AND kind=? AND value=? AND state='ok'", i, kind, value):  # an older answer stays
                store.run("INSERT OR REPLACE INTO ref_answers(source,kind,value,time,state,found,note,sha256) VALUES(?,?,?,?,'error','[]',?,'')", i, kind, value, store.now(), err)
            if r and r["enabled"] and (r["pause"] or "") <= store.now():
                p = getattr(e, "pause", 0)
                store.run("UPDATE ref_sources SET error=?, fix=?, pause=? WHERE id=?", err, fix, _later(p) if p else None, i)
        with _lock:
            q = _q.get(i)
            if q:
                q.pop(0)
            more = bool(q)
        if more and r and r["enabled"] and not (r["pause"] or "") > store.now():
            time.sleep(s.get("gap", 1))


def asked_name(host, known=False):
    """The name to ask about, or '' when the outside world must not or cannot be asked."""
    host = host.lower().removeprefix("www.")
    reg = rules.registrable(host)
    if host in config.demo_hosts() or not rules.looks_like_domain(reg) or reg.endswith((".test", ".example", ".onion", ".invalid", ".localhost")):
        return ""
    if host in PLATFORMS or reg in PLATFORMS or any(host.endswith("." + p) for p in PLATFORMS):
        return "" if host in PLATFORMS else host
    return "" if not known and intel.trusted(host) else reg


def registrant(info):
    """A registrant that the public record shows and that is not a privacy service."""
    reg = (info or {}).get("registration") or {}
    if reg.get("registrant_hidden"):
        return []
    c = [x for x in [reg.get("contact_email"), *(reg.get("registrant") or [])] if isinstance(x, str) and x.strip() and not PRIVACY.search(x) and not (reg.get("registrar") and x.lower() in reg["registrar"].lower())]
    c = [x for x in c if "@" not in x or not re.match(r"(?i)abuse|hostmaster|dns", x)]
    return c[:1]


def questions(site, known=False):
    """[(kind, value)] worth asking for one website. `known`: also about well-known websites, for their own page, never for links."""
    q = asked_name(site["host"], known)
    if not q:
        return []
    f = profile.facts(site["host"])
    info = f[0] if f else {}
    out = [("domain", q)]
    if not profile.cdn_of(info, None):  # everyone shares the addresses of a content delivery network
        out += [("ip", ip) for ip in list(dict.fromkeys(i["ip"] for x in f[:10] for i in x.get("ips", []) if ":" not in i["ip"] and is_ip(i["ip"])))[:3]]
    if known:  # who runs the server: useful to read, no reason to link two websites
        out += [("net", i["ip"]) for i in (info.get("ips") or [])[:2] if is_ip(i["ip"])]
    common = knowledge.get()["common_nameservers"]
    out += [("ns", n.lower().rstrip(".")) for n in info.get("dns", {}).get("NS", []) if not any(c in n.lower() for c in common)][:1]
    return out + [("reg", x) for x in registrant(info)]


def on():
    return store.rows("SELECT * FROM ref_sources WHERE enabled=1 ORDER BY added, rowid")


def request(sites, again=False):
    """Queue what is missing or older than a week. Returns the number of new questions."""
    n, old = 0, (datetime.now(timezone.utc) - KEEP).isoformat(timespec="seconds")
    wants = list(dict.fromkeys(q for s in sites for q in questions(s, True)))
    for r in on():
        s = built(r)
        for kind, value in wants:
            if kind not in s["asks"]:
                continue
            a = store.one("SELECT time,state FROM ref_answers WHERE source=? AND kind=? AND value=?", r["id"], kind, value)
            if a and a["state"] == "ok" and a["time"] > old and not again:
                continue
            with _lock:
                q = _q.setdefault(r["id"], [])
                if (kind, value) not in q:
                    q.append((kind, value))
                    n += 1
                if r["id"] not in _threads:
                    t = _threads[r["id"]] = threading.Thread(target=_work, args=(r["id"],), daemon=True)
                    t.start()
    return n


def open_questions(sites=None):
    """How many are still waiting, all or only those about these websites."""
    want = {q for s in sites for q in questions(s, True)} if sites is not None else None
    with _lock:
        return sum(1 for q in _q.values() for x in q if want is None or x in want)


def answers(kind, value):
    """Answers of the websites that are switched on now."""
    rs = store.rows("SELECT a.*, s.name FROM ref_answers a JOIN ref_sources s ON s.id=a.source WHERE a.kind=? AND a.value=? AND s.enabled=1", kind, value)
    for r in rs:
        r["found"] = json.loads(r["found"])
    return rs


def about(site):
    """Everything the reference websites said about one website, for its own page."""
    out, qs = [], questions(site, True)
    for r in on():
        s = built(r)
        if not (mine := [(k, v) for k, v in qs if k in s["asks"]]):
            continue
        got, notes, last = [], [], ""
        for k, v in mine:
            a = store.one("SELECT * FROM ref_answers WHERE source=? AND kind=? AND value=?", r["id"], k, v)
            if a:
                last = max(last, a["time"])
                notes += [a["note"]] if a["state"] == "error" else []
                got += [{"about": v, "text": say(f), "kind": f["k"], "bad": bool(f.get("bad")), "names": f.get("names") if f["k"] == "cert" else None, "issuer": f.get("issuer"), "first": f.get("first"), "last": f.get("last")} for f in json.loads(a["found"])]
        with _lock:
            wait = any(q in _q.get(r["id"], []) for q in mine)
        out.append({"id": r["id"], "name": r["name"], "site": r["site"], "gives": s.get("gives", ""), "state": "asking" if wait else "error" if notes and not got else "ok" if last else "never", "note": (notes or [""])[0], "time": last, "total": len(got), "found": got[:300]})
    return {"sources": out, "asked": [v for _, v in qs], "possible": bool(qs)}


def test(i):
    """One real question with a harmless example."""
    r = row(i)
    s = built(r)
    kind = next(iter(s["asks"]))
    example = (s.get("example") or {}).get(kind) or {"domain": "iana.org", "ip": "192.0.43.8", "net": "192.0.43.8", "ns": "a.iana-servers.net", "reg": "Internet Assigned Numbers Authority"}[kind]
    if s.get("key") == "needed" and not secrets_file.has("ref:" + i):
        return {"ok": False, "error": "%s needs a key." % r["name"], "fix": "Get one at %s and enter it here." % (s.get("get") or r["site"])}
    one = {**s, "asks": {kind: s["asks"][kind][:1]}}
    try:
        t = time.time()
        found, _ = ask(one, kind, example)
        store.run("UPDATE ref_sources SET last_ok=?, error=NULL, fix=NULL, pause=NULL WHERE id=?", store.now(), i)
        return {"ok": True, "asked": example, "found": len(found), "ms": round((time.time() - t) * 1000), "sample": [say(f) for f in found[:4]]}
    except Failed as e:
        store.run("UPDATE ref_sources SET error=?, fix=? WHERE id=?", e.error, e.fix, i)
        return {"ok": False, "error": e.error, "fix": e.fix}


def say(f):
    """One finding in words."""
    k, span = f["k"], " to ".join(dict.fromkeys(x for x in (f.get("first"), f.get("last")) if x))
    t = {"ip": "%s on %s" % (f.get("d"), f.get("ip")), "ns": "%s uses %s" % (f.get("d"), f.get("ns")), "nsh": "%s used %s" % (f.get("d"), f.get("ns")), "cert": "Certificate for %s" % ", ".join(f.get("names", [])[:4]), "redirect": "Redirect %s %s" % (f.get("way"), f.get("d")),
         "link": "Mentioned by %s" % f.get("d"), "reg": "%s registered by %s" % (f.get("d"), f.get("who")), "sub": "Subdomain %s" % f.get("d"), "url": "%s" % f.get("url"), "seen": "Named together with %s" % f.get("d")}.get(k) or f.get("text", "")
    return t + (" (%s)" % span if span else "")
