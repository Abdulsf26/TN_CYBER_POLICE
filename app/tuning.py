"""Settings that decide how far a result is trusted, and how often a failed step is tried again.

No single source is believed blindly. Every finding gets a confidence of 0 to 99 percent:
  one connection   = weight of its kind x reliability of its source
  several of them  = 1 - (1-a)(1-b)..., so independent findings support each other but never reach certainty
  a red flag       = weight x confidence of the evidence behind it; only a person can set it to 100 or to 0
The numbers are starting values, chosen from what investigators report (CORRELATION_RESEARCH.md), not measured.
"""
import time

from . import store

LINKS = {  # id: (name, weight)
    "pay": ("Same payment identifier (UPI ID, account, wallet, GSTIN)", 90),
    "contact": ("Same phone, email or social media account", 85),
    "track": ("Same analytics or chat account", 85),
    "cert": ("Same SSL certificate", 85),
    "text": ("Similar page text (times how alike it is)", 85),
    "reg": ("Same registrant", 60),
    "link": ("Redirect or page reference", 50),
    "record": ("Named in one earlier record", 50),
    "ip": ("Same IP address", 40),
    "born": ("Registered together at one registrar", 30),
    "name": ("Similar name", 25),
    "together": ("Named together by a website you added", 20),
    "icon": ("Same website icon", 20),
    "ns": ("Same nameserver", 12)}
SOURCES = {
    "app": ("This app's own examination", 98),
    "db": ("Linked databases", 90),
    "certs": ("Certificate logs (Cert Spotter, crt.sh)", 95),
    "pdns": ("DNS collections (Mnemonic, Robtex, Subdomain Center, THC, RIPEstat, ipwho.is, CIRCL, OTX, HackerTarget, ViewDNS, Shodan)", 85),
    "scan": ("Scanners (urlscan.io, VirusTotal)", 88),
    "abuse": ("Abuse lists (URLhaus, ThreatFox, PhishStats)", 85),
    "whois": ("Registrant search (Whoxy)", 80),
    "own": ("Websites you added", 50)}
OF = {"certspotter": "certs", "crtsh": "certs", "urlscan": "scan", "virustotal": "scan", "urlhaus": "abuse", "threatfox": "abuse", "phishstats": "abuse", "whoxy": "whois", "own_lookup": "app"}
PROOF = {
    "record": ("Read directly from public records or the page address (registration, DNS, certificate, redirect)", 95),
    "listed": ("Entry in a blacklist, complaint or earlier report", 85),
    "form": ("Seen in a form, link or QR code of the page", 90),
    "wording": ("Wording found in the page or its screenshot", 70),
    "alike": ("Resemblance to a brand or a known name", 65),
    "linked": ("Connected with other websites, when no better figure is known", 60)}
KIND = {**dict.fromkeys("d_recent d_privacy d_infra_change d_dns_change d_tls c_redirect p_other_domain p_changes c_new_risky".split(), "record"),
        **dict.fromkeys("d_blacklist i_action i_reports i_complaints i_payment".split(), "listed"),
        **dict.fromkeys("c_sensitive c_login c_malware p_qr p_link p_gateway_unknown p_crypto p_anonymous p_multiple p_upi_mismatch".split(), "form"),
        **dict.fromkeys("d_lookalike i_similar c_brand c_fake_identity".split(), "alike"),
        **dict.fromkeys("d_bad_host d_shared_infra i_malicious i_blacklisted c_similar".split(), "linked")}  # everything else: wording
LIMITS = {
    "strong": ("A connection is strong from", 75, "%"),
    "medium": ("A connection is medium from", 40, "%"),
    "cluster": ("Two domains join one cluster from", 55, "%"),
    "sure": ("A category below this needs further examination", 50, "%"),
    "model": ("How much the opinion of the AI model counts", 30, "%"),
    "ident": ("Identifiers below this are not used to connect cases", 50, "%")}
RETRY = {  # id: (name, retries, seconds before the first retry, what is retried)
    "capture": ("Opening a website", 3, 3, "Timeout, failed route, server error. A page that does not exist (404) is not asked again."),
    "monitor": ("Live monitoring check", 3, 3, "The same, before a website is reported as offline."),
    "domain": ("Domain, IP and certificate lookup", 3, 2, "Timeout or an overloaded registry."),
    "refs": ("Reference websites", 3, 3, "Timeout or server error. A refused key or a reached limit is not asked again."),
    "database": ("Linked databases and imports", 3, 3, "No answer or a broken connection. A wrong password is never tried again, so the account is not locked."),
    "feeds": ("Blacklist feeds", 3, 5, "Timeout or server error."),
    "model": ("Local or cloud AI model", 3, 2, "Timeout, overload or server error.")}
GROUPS = {"links": LINKS, "sources": SOURCES, "proof": PROOF, "limits": LIMITS}


def get():
    s = store.get_setting("tuning", {})
    return {**{g: {k: s.get(g, {}).get(k, v[1]) for k, v in items.items()} for g, items in GROUPS.items()},
            "retry": {k: {"times": v[1], "wait": v[2], **s.get("retry", {}).get(k, {})} for k, v in RETRY.items()}}


def public():
    now = get()
    return {"groups": {g: [{"id": k, "name": v[0], "value": now[g][k], "usual": v[1]} for k, v in items.items()] for g, items in GROUPS.items()},
            "retry": [{"id": k, "name": v[0], "help": v[3], **now["retry"][k], "usual": v[1], "usual_wait": v[2]} for k, v in RETRY.items()]}


def _number(v, name, low, high):
    try:
        n = int(str(v).strip())
    except ValueError:
        n = None
    if n is None or not low <= n <= high:
        raise ValueError("%s: enter a whole number from %d to %d." % (name, low, high))
    return n


def save(b):
    new = get()
    for g, items in GROUPS.items():
        for k, v in (b.get(g) or {}).items():
            if k in items:
                new[g][k] = _number(v, items[k][0], 0 if g != "limits" else 1, 99)
    for k, v in (b.get("retry") or {}).items():
        if k in RETRY:
            new["retry"][k] = {"times": _number(v.get("times"), RETRY[k][0] + ", retries", 0, 10), "wait": _number(v.get("wait"), RETRY[k][0] + ", seconds", 0, 300)}
    if new["limits"]["medium"] >= new["limits"]["strong"]:
        raise ValueError("The limit for medium must be below the limit for strong.")
    store.set_setting("tuning", new)
    store.system_log("tuning_changed", b)


def reset(part):
    s = store.get_setting("tuning", {})
    for k in (["retry"] if part == "retry" else list(GROUPS)):
        s.pop(k, None)
    store.set_setting("tuning", s)
    store.system_log("tuning_reset", part)


# ---- confidence ----

def together(parts):
    """Combine independent confidences of 0 to 1. Never certain."""
    left = 1
    for p in parts:
        left *= 1 - max(0, min(p, .99))
    return min(1 - left, .99)


def links(found, t=None):
    """found: [(kind, reliability id, factor)]. One kind counts once, with its best evidence; several sources make that evidence firmer."""
    t, by = t or get(), {}
    for kind, src, factor in found:
        x = by.setdefault(kind, {})
        x[src] = max(x.get(src, 0), factor)
    return round(100 * together(t["links"].get(k, 20) / 100 * together(t["sources"].get(s, 50) / 100 * f for s, f in x.items()) for k, x in by.items()))


def strength(pc, t=None):
    m = (t or get())["limits"]
    return "strong" if pc >= m["strong"] else "medium" if pc >= m["medium"] else "weak"


def proof(flag, t=None):
    return (t or get())["proof"][KIND.get(flag, "wording")]


# ---- trying again ----

def plan(area):
    r = get()["retry"][area]
    return r["times"], r["wait"]


def wait(area, n):
    """Seconds before retry n (1, 2, 3...): each wait is twice the one before, at most a minute."""
    return min(60, plan(area)[1] * 2 ** (n - 1))


def pause(area, n):
    time.sleep(wait(area, n))


def again(area, fn, temporary):
    """Run fn. Failures that can pass by themselves are tried again; every other failure is reported at once."""
    times = plan(area)[0]
    for n in range(times + 1):
        if n:
            pause(area, n)
        try:
            return fn()
        except Exception as e:
            if n >= times or not temporary(e):
                e.tries = n + 1
                raise
