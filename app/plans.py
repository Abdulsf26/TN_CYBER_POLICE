"""What is done when a page cannot be captured, for each kind of failure.

First what the app may do by itself: wait and ask again, another exit route, a second name service, the other form of the address, an
older public copy. Then what only a person can do. No login, no solving of bot checks, no hiding of what the browser is.
"""
import re
from urllib.parse import urlsplit

from . import rules, store

GONE = (400, 404, 405, 410, 451)
SWITCHES = [("archive", "Look for an older public copy in two web archives", "Sends the address, without its parameters, to archive.org and arquivo.pt."),
            ("obscura", "Use the small browser Obscura when Chromium hangs", "It opens heavy pages with little memory. It must be installed under Setup."),
            ("dns", "Ask a second name service", "When the name cannot be found here, Cloudflare and Google are asked for it. Internet providers block websites this way."),
            ("forms", "Try the other form of the address", "https instead of http, and with www.")]
# outcome: (how it is tried again, look in the archive, what a person can do)
PLAN = {
    "page_unavailable": ("time", True, ["If the server is only overloaded, run it again later. Live monitoring reports when it comes back.", "Ask the hosting company to preserve the data, with a legal request."]),
    "timeout": ("time", True, ["Run it again at another time of day. Some fraud websites are online only for hours.", "Add an exit route in India if other pages load well."]),
    "dns_failure": ("time", True, ["Ask the registrar who registered the name and which servers it used.", "Open the Infrastructure tab: earlier IP addresses and names are listed there."]),
    "domain_expired": ("", True, ["Watch the name. Expired fraud names are often registered again.", "Ask the last registrar for the registrant details."]),
    "geo_blocked": ("route", True, ["Add an exit route in India, best on a home or mobile connection: many fraud websites hide from data centres.", "The page may open in the window on a computer of your office."]),
    "access_denied": ("route", True, ["Open the page in the window on an office computer.", "Add another exit route under Settings."]),
    "captcha": ("wait", True, ["Open the page in the window and answer the check yourself. The capture then goes on by itself."]),
    "login_required": ("", True, ["Do not log in with a private account.", "Ask the complainant for screenshots and the exact address.", "Request the content from the platform with a legal notice."]),
    "private_profile": ("", True, ["Do not follow or message the profile.", "Note the user name and the number of the profile, then ask the platform to preserve the account.", "Ask the complainant for the chat and screenshots."]),
    "account_suspended": ("", True, ["Ask the platform or the hosting company to preserve the data: it is often deleted after some weeks.", "Search for the same user name on other platforms."]),
    "route_failed": ("route", False, ["Check the exit routes under Settings."]),
    "interrupted": ("", False, ["Request the page again."]),
}


def switches():
    return {k: True for k, _, _ in SWITCHES} | store.get_setting("fallbacks", {})


def save(b):
    store.set_setting("fallbacks", {k: bool(b.get(k)) for k, _, _ in SWITCHES})
    store.system_log("fallbacks_changed", store.get_setting("fallbacks"))


def again(att, pool, tried):
    """Can another try change this outcome? Returns why, or ''. tried: the attempts so far."""
    o, st = att["outcome"], att.get("http_status")
    if st == 429 and tried < 3:
        return "The server asks for a pause"
    if o in ("geo_blocked", "access_denied"):
        return "Through another exit route" if len(pool) > 1 else ""
    if o == "captcha":
        return "The bot check may let another exit route pass" if len(pool) > 1 and tried < 2 else ""
    if o == "dns_failure":
        return "The name service had a temporary fault" if "(temporary)" in (att.get("detail") or "") else ""
    if o == "route_failed":
        return "The exit route failed"
    if o in ("timeout", "page_unavailable") and st not in GONE:
        return "The server may answer later"
    return ""


def pause_asked(headers):
    """Seconds the server asks to wait."""
    v = str({k.lower(): v for k, v in (headers or {}).items()}.get("retry-after", "")).strip()
    return min(120, int(v)) if v.isdigit() else 0


def other_forms(url, att):
    """The same website under another form of its address: [(address, what is different)]."""
    u, st = urlsplit(url), att.get("http_status")
    host = (u.hostname or "").lower()
    if att["outcome"] not in ("dns_failure", "page_unavailable", "timeout") or st or u.port or not rules.looks_like_domain(host):
        return []
    rest = (u.path or "/") + ("?" + u.query if u.query else "")
    out = []
    if u.scheme == "http" and att["outcome"] != "dns_failure":
        out.append(("https://%s%s" % (host, rest), "https instead of http"))
    if host == rules.registrable(host) and not re.fullmatch(r"[\d.]+", host):
        out.append(("%s://www.%s%s" % (u.scheme, host, rest), "with www."))
    return out


def advice(outcome):
    return PLAN[outcome][2] if outcome in PLAN else []


def wants_copy(outcome):
    return outcome in PLAN and PLAN[outcome][1]
