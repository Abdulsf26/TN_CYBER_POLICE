"""Capture one page in a fresh sandboxed Chromium that is destroyed afterwards. The job arrives as JSON on stdin.

job: {url, scope: [domains], out: dir, route, demo_hosts, timeout, quick}   quick: main page only, used by monitoring
"""
import atexit
import hashlib
import json
import os
import pathlib
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit

from .. import pagecheck, registry, rules
from . import details, proxy

VIEW = {"width": 1366, "height": 900}
MAX_FILE, MAX_FILES, MAX_TOTAL = 8 * 1024 * 1024, 400, 80 * 1024 * 1024

PAGE_JS = r"""() => {
 const t = e => (e ? (e.innerText || e.textContent || '') : '').trim().slice(0, 300);
 const vis = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
 const lab = e => t(e.labels && e.labels[0]) || e.getAttribute('aria-label') || e.placeholder || '';
 const field = e => ({tag: e.tagName.toLowerCase(), type: e.type || '', name: e.name || e.id || '', label: lab(e), autocomplete: e.autocomplete || '', required: !!e.required, visible: vis(e)});
 const q = (s, r = document) => [...r.querySelectorAll(s)];
 return {
  title: document.title, lang: document.documentElement.lang, canonical: (document.querySelector('link[rel=canonical]') || {}).href || '',
  meta: q('meta[name],meta[property]').slice(0, 80).map(m => [m.name || m.getAttribute('property'), (m.content || '').slice(0, 500)]),
  forms: q('form').slice(0, 40).map(f => ({action: f.getAttribute('action') || '', method: (f.method || 'get').toLowerCase(), text: t(f), fields: q('input,select,textarea', f).slice(0, 60).map(field), buttons: q('button,input[type=submit]', f).slice(0, 10).map(b => t(b) || b.value || '')})),
  loose: q('input,select,textarea').filter(e => !e.form).slice(0, 60).map(field),
  links: q('a[href]').slice(0, 800).map(a => ({text: t(a).slice(0, 120), href: a.href})),
  buttons: q('button,[role=button]').slice(0, 60).map(t).filter(Boolean),
  images: q('img').slice(0, 200).map(i => ({src: i.currentSrc || i.src, alt: i.alt, w: i.naturalWidth, h: i.naturalHeight})),
  frames: q('iframe').slice(0, 40).map(f => f.src), scripts: q('script[src]').slice(0, 200).map(s => s.src),
  height: Math.max(document.body ? document.body.scrollHeight : 0, document.documentElement.scrollHeight)
 }}"""

SHOWN = {"viewport.png": "First view of the page", "screenshot.png": "Screenshot of the whole page", "pages/phone.png": "The page as a phone sees it", "response_body.txt": "HTTP answer saved", "page.html.txt": "Page source saved",
         "text.txt": "Visible text saved", "page.mhtml": "Offline copy saved"}
CLAIMS = [("Guaranteed or unrealistic returns", r"guaranteed (?:returns?|profits?|income)|double your (?:money|investment)|\b\d{2,4}\s?% (?:daily|weekly|monthly|returns?|profit)|risk[- ]free (?:investment|trading|profit)"),
          ("Urgency or threat", r"(?:account|card|sim|number|connection|service) (?:will be|has been|is) (?:blocked|suspended|deactivated|frozen|disconnected)|act now|within \d+ ?(?:hours?|hrs|minutes)|last chance|immediately|legal action|arrest warrant|digital arrest"),
          ("KYC or verification pressure", r"(?:update|complete|verify|expired?) (?:your )?(?:e-?)?kyc|kyc (?:update|expired?|pending|verification)|verify your (?:account|identity|card|pan|aadhaar)"),
          ("Asks for secrets", r"(?:enter|share|provide|confirm) (?:your )?(?:otp|pin|cvv|password|upi pin|atm pin)"),
          ("Prize or lottery", r"you(?:'ve| have)? won\b(?!['’]t)|lucky (?:draw|winner)|claim (?:your )?(?:prize|reward|gift|cashback)|\blottery\b"),
          ("Easy job or task income", r"(?:earn|make) (?:up to )?(?:₹|rs\.?|inr|\$)\s?[\d,]+ (?:per|a|every) (?:day|week|hour)|work from home|part[- ]time job|like and subscribe to earn"),
          ("Advance fee", r"(?:processing|registration|security|activation|clearance) (?:fee|deposit|charge)|pay .{0,30}to (?:release|unlock|withdraw)"),
          ("Remote-access app or APK", r"anydesk|teamviewer|quick ?support|rustdesk|download (?:the |our )?apk|\.apk\b"),
          ("Claims an authority", r"reserve bank of india|\brbi\b|income tax department|customs department|\btrai\b|\bcbi\b|cyber (?:police|cell)|enforcement directorate|npci"),
          ("Crypto payment", r"\busdt\b|send (?:btc|bitcoin|crypto)|binance pay|trc-?20")]


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def around(text, a, b, room=50):
    """The words round a match, never cut inside a word."""
    i, j = max(0, a - room), min(len(text), b + room)
    if i and text[i - 1] != " ":
        i = min((text.find(" ", i, a) + 1) or a, a)
    if j < len(text) and text[j] != " ":
        j = max(text.rfind(" ", b, j), b)
    return text[i:j].strip()


def elements(page, text, final_url):
    """Registration, login and payment forms, contact details and suspicious claims."""
    found = []
    groups = [(f["fields"], f["text"] + " " + " ".join(f["buttons"]), urljoin(final_url, f["action"]) if f["action"] else final_url) for f in page["forms"]]
    if page["loose"]:
        groups.append((page["loose"], " ".join(page["buttons"]), "handled by script"))
    for fields, label, action in groups:
        shown = [f for f in fields if f["type"] != "hidden"]
        if not shown:
            continue
        names = " ".join("%s %s %s %s" % (f["name"], f["label"], f["autocomplete"], f["type"]) for f in shown).lower()
        pw = sum(f["type"] == "password" for f in shown)
        low = label.lower()
        kinds = []
        if re.search(r"cc-(?:number|csc|exp)|card.?(?:no|num)|cvv|cvc|expiry|upi.?(?:id|pin)|\bvpa\b", names) or re.search(r"\bpay (?:now|₹|rs)|proceed to pay|make payment", low):
            kinds.append("payment")
        if pw and re.search(r"sign ?up|register|create (?:an )?account|confirm.?pass|re-?enter pass", names + " " + low) or re.search(r"\bregister(?: now)?\b|sign ?up|registration", low) and len(shown) >= 3:
            kinds.append("registration")
        elif pw or re.search(r"\botp\b|one.time", names):
            kinds.append("login")
        if re.search(r"aadha+r|\bpan\b|\botp\b|cvv|atm.?pin|upi.?pin", names):
            kinds.append("collects sensitive data")
        if not kinds:
            kinds.append("search" if re.search(r"search|\bq\b", names) else "other form")
        host = urlsplit(action).hostname
        found.append({"kind": " + ".join(kinds), "sends_to": action, "other_site": bool(host and rules.registrable(host) != rules.registrable(urlsplit(final_url).hostname or "")),
                      "fields": [f["label"] or f["name"] or f["type"] for f in shown][:30]})
    contacts, seen = [], set()
    sources = [(l.strip(), "page text") for l in text.splitlines() if l.strip()] + [(re.sub(r"^(?:tel|mailto|sms):", "", a["href"]).split("?")[0], "link") for a in page["links"] if a["href"].startswith(("tel:", "mailto:", "sms:"))] \
        + [(a["href"], "link") for a in page["links"] if re.match(r"https?://(?:www\.)?(?:wa\.me|api\.whatsapp\.com|t\.me|telegram\.me|instagram\.com|facebook\.com)/|upi:", a["href"])]
    for s, where in sources:
        for e in rules.extract(s, "phone" if where == "link" and re.match(r"\+?[\d -]+$", s) else None)[0]:
            if e["type"] in ("phone", "email", "upi", "social", "bank_account", "ifsc", "crypto_wallet") and (e["type"], e["value"]) not in seen:
                seen.add((e["type"], e["value"]))
                contacts.append({"type": e["type"], "value": e["value"], "where": where})
    claims, flat = [], re.sub(r"\s+", " ", text)
    for label, rx in CLAIMS:
        hits, end = [], -1
        for m in re.finditer(rx, flat, re.I):
            if m.start() > end and len(hits) < 3:  # a match inside the last quote would only repeat it
                hits.append(around(flat, m.start(), m.end()))
                end = m.end() + 50
        if hits:
            claims.append({"claim": label, "quotes": hits})
    return {"forms": found, "contacts": contacts, "claims": claims}


def judge(status, error, text, title, final_url, start_url, plog, analysis, headers):
    """Name the result: ok, or one of the failure types the diagram lists."""
    host = (urlsplit(final_url or start_url).hostname or "").lower()
    mine = [p for p in plog if p["host"].lower().rstrip(".") in (host, (urlsplit(start_url).hostname or "").lower())]
    last = next((p for p in reversed(mine) if p["decision"] != "allowed"), None)
    err = error or ""
    if (err or status == 502) and last and not (mine and mine[-1]["decision"] == "allowed" and status):
        r = last["reason"]
        if r == "dns_failure":
            return "dns_failure", "The domain name does not resolve. " + last["detail"]
        if r.startswith("blocked"):
            return "blocked_unsafe", "Refused for safety: " + last["detail"]
        if r == "timeout":
            return "timeout", "The server did not accept a connection in time."
        if r == "route_failed":
            return "route_failed", last["detail"]
        return "page_unavailable", "Could not connect: " + last["detail"]
    if "NAME_NOT_RESOLVED" in err:
        return "dns_failure", "The domain name does not resolve."
    if re.search(r"TIMED_OUT|Timeout \d+ms|timeout", err):
        return "timeout", "The page did not load in time."
    if "TOO_MANY_REDIRECTS" in err:
        return "page_unavailable", "The site redirects in an endless loop."
    if "Download is starting" in err or "ERR_ABORTED" in err and status is None:
        return "download_blocked", "The address starts a file download. Downloads are disabled."
    if err and status is None:
        return "page_unavailable", err.splitlines()[0][:300]
    low = re.sub(r"\s+", " ", (title + " \n " + text).lower())
    short = len(low) < 1500
    hd = {k.lower(): v for k, v in headers.items()}
    challenge = re.search(CHALLENGE, low)
    if hd.get("cf-mitigated") == "challenge" or challenge and (short or status in (403, 429, 503)):
        return "captcha", "The site shows a CAPTCHA or bot check. It was recorded, not bypassed."
    if status == 451 or short and re.search(r"not available in your (?:country|region|location)|unavailable in your (?:country|region)|geo.?(?:blocked|restricted)|blocked in your country", low):
        return "geo_blocked", "The site refuses visitors from this location."
    if short and re.search(r"(?:url|website|site|page|content).{0,40}blocked .{0,60}(?:instructions?|orders?|directions?) .{0,40}(?:government|authority|department of telecom|dot\b|court)", low):
        return "geo_blocked", "The internet provider blocks this website by order. Another exit route may reach it."
    if short and re.search(r"(?:this )?domain (?:name )?(?:has )?(?:is )?expired|domain .{0,40}(?:pending renewal|has expired)|renew (?:this|your) domain", low):
        return "domain_expired", "The registrar shows an expiry page for this domain."
    if short and re.search(r"account (?:has been |is |was )?(?:suspended|disabled|terminated|deactivated)|this account doesn.t exist|user has been banned", low):
        return "account_suspended", "The page says the account is suspended."
    if short and re.search(r"(?:account|profile) is private|private (?:account|profile)|follow this account to see", low):
        return "private_profile", "The profile is private."
    login = any("login" in f["kind"] for f in analysis["forms"])
    moved = urlsplit(final_url).path != urlsplit(start_url).path
    if status == 401 or short and re.search(r"(?:please )?(?:log ?in|sign ?in) (?:to (?:continue|view|see|access)|required)|you must (?:be logged|log|sign) ?in|login required", low) \
            or login and moved and re.search(r"(?i)/(?:log-?in|sign-?in|auth|accounts/login)", urlsplit(final_url).path) and not re.search(r"(?i)log-?in|sign-?in", urlsplit(start_url).path):
        return "login_required", "The content is behind a login."
    if status in (403, 407, 429):
        return "access_denied", "The server refused access (HTTP %d)." % status
    if status and status >= 400:
        return "page_unavailable", "The server answered HTTP %d." % status
    if error:
        return "partial", "Loaded partly: " + error.splitlines()[0][:200]
    return "ok", "Page captured."


CHALLENGE = r"verify (?:that )?you are (?:a )?human|just a moment|checking your browser|are you a robot|unusual traffic|complete the captcha|solve the captcha|press and hold|attention required|verifying your connection|one moment, please|human or a bot|bot or not"


def settle(page, seconds=25):
    """Many bot checks test the browser by script and then open the page without any click. Wait for that; press and solve nothing.
    Returns the seconds waited, 0 when there was no check, None when it stayed."""
    from playwright.sync_api import Error
    began, met = time.monotonic(), False
    while time.monotonic() - began < seconds:
        try:
            low = re.sub(r"\s+", " ", page.title() + " " + page.evaluate("document.body ? document.body.innerText : ''"))
            mark = page.evaluate("!!document.querySelector('script[src*=\"challenge-platform\"][src*=\"orchestrate\"],script[src*=\"awswaf\"],#challenge-form,#challenge-running,#challenge-container,iframe[src*=\"captcha-delivery.com\"]')")
        except Error:  # the page is just changing, which is what we wait for
            page.wait_for_timeout(500)
            continue
        if len(low) >= 1500 or not (re.search(CHALLENGE, low.lower()) or mark and len(low) < 400):
            return round(time.monotonic() - began, 1) if met else 0
        met = True
        page.wait_for_timeout(500)
    return None


def rdap(domain, port):
    """Registration dates from the registry itself, fetched through the same guarded proxy."""
    op = urllib.request.build_opener(urllib.request.ProxyHandler({"http": "http://127.0.0.1:%d" % port, "https": "http://127.0.0.1:%d" % port}))
    try:
        d, _ = registry.rdap(registry.rdap_url(domain), "https://rdap.org/domain/" + domain, op, 10)
        ev = {e.get("eventAction"): e.get("eventDate") for e in d.get("events", [])}
        reg = next((x[3] for e in d.get("entities", []) if "registrar" in e.get("roles", []) for x in (e.get("vcardArray") or [0, []])[1] if x[0] == "fn"), "")
        return {"domain": domain, "registered": ev.get("registration"), "expires": ev.get("expiration"), "changed": ev.get("last changed"),
                "registrar": reg, "status": d.get("status", []), "nameservers": [n.get("ldhName") for n in d.get("nameservers", [])]}
    except urllib.error.HTTPError as e:
        return {"domain": domain, "error": "not registered" if e.code == 404 else "HTTP %d" % e.code}
    except Exception as e:
        return {"domain": domain, "error": str(e)[:200]}


def tell(stage, text, state="ok", **more):
    """One line for the person who watches. The parent process reads it while the browser still works."""
    print(json.dumps({"live": {"stage": stage, "text": str(text)[:500], "state": state, **more}}), flush=True)


def capture(job):
    from playwright.sync_api import Error, sync_playwright
    out = pathlib.Path(job["out"])
    for d in ("resources", "pages", "clone"):
        (out / d).mkdir(parents=True)
    began = time.monotonic()
    guard = proxy.Guard(job["route"], {k: tuple(v) for k, v in job["demo_hosts"].items()}, second=job.get("second_dns", False))
    server, port = proxy.start(guard)
    tmo = job["timeout"] * 1000
    rec = {"format": "patrol-capture-1", "requested_url": job["url"], "approved_scope": job["scope"], "started_utc": utc(),
           "started_local": datetime.now().astimezone().isoformat(timespec="seconds"), "exit_route": proxy.route_label(job["route"]), "tls_error": None}
    nav, responses, reqs, console, blocked, url_changes, error = [], [], [], [], [], [], None
    page_info, text, html, status, headers = {"title": "", "meta": [], "forms": [], "loose": [], "links": [], "buttons": [], "images": [], "frames": [], "scripts": [], "height": 0}, "", "", None, {}
    profile = tempfile.mkdtemp(prefix="profile_")
    files, refused = {}, []

    def save(name, data):
        data = data.encode("utf-8", "replace") if isinstance(data, str) else data
        (out / name).write_bytes(data)
        files[name] = {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}  # hashed at capture, before leaving the browser process
        if not rec.get("no_answer") and (name in SHOWN or name.startswith("pages/")):
            what = SHOWN.get(name) or "Picture of a linked page"
            if name.endswith(".png"):
                tell("picture", what, pic=name, sha256=files[name]["sha256"])
            elif name in SHOWN:
                tell("saved", what + ", %d KB" % max(1, len(data) // 1024))

    with sync_playwright() as p:
        args = ["--disable-quic", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp", "--disable-background-networking", "--disable-sync",
                "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1", "--no-first-run", "--disable-extensions", *(["--disable-dev-shm-usage"] if sys.platform == "linux" else [])]

        def small():
            """Obscura instead of Chromium: the same proxy, the same rules, own process without disk storage. Scripts run without a compiler (jitless),
            which closes the way most attacks on a script engine take; this program has no sandbox of its own like Chromium."""
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                n = s.getsockname()[1]
            o = subprocess.Popen([job["obscura"], "--v8-flags=--jitless", "serve", "--quiet", "--port", str(n), "--proxy", "http://127.0.0.1:%d" % port],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            atexit.register(o.kill)
            for _ in range(200):
                try:
                    urllib.request.build_opener(urllib.request.ProxyHandler({})).open("http://127.0.0.1:%d/json/version" % n, timeout=1).read()
                    break
                except OSError:
                    if o.poll() is not None:
                        raise RuntimeError("Obscura did not start.")
                    time.sleep(.05)
            c = p.chromium.connect_over_cdp("http://127.0.0.1:%d" % n, timeout=15000).new_context(viewport=VIEW, locale="en-IN", timezone_id="Asia/Kolkata")
            c.set_default_timeout(15000)
            rec["browser_sandbox"] = False
            return c

        def launch(ignore_tls, phone=None):
            if job.get("obscura"):
                if ignore_tls:
                    raise RuntimeError("Obscura does not open a page with a bad certificate.")
                return small()
            sandbox = not os.environ.get("PATROL_NO_SANDBOX")
            c = p.chromium.launch_persistent_context(profile, headless=not (job.get("window") and not phone), chromium_sandbox=sandbox, args=args, viewport=details.PHONE if phone else VIEW, accept_downloads=False,
                                                     **({"user_agent": phone, "is_mobile": True, "has_touch": True} if phone else {}),
                                                     ignore_https_errors=ignore_tls, service_workers="block", locale="en-IN", timezone_id="Asia/Kolkata",
                                                     proxy={"server": "http://127.0.0.1:%d" % port, "bypass": "<-loopback>"})
            rec["browser_sandbox"] = sandbox
            c.set_default_timeout(15000)
            return c

        tell("browser", "Opening %s, exit route %s" % (job["url"], rec["exit_route"]), "busy")
        ctx = launch(False)
        ua = ctx.pages[0].evaluate("navigator.userAgent") if ctx.pages else ""
        ver = re.search(r"Chrome/([\d.]+)", ua)
        if job.get("obscura"):
            ctx.new_page()
            ua = ctx.pages[0].evaluate("navigator.userAgent")
        rec.update(browser="Obscura " + job["obscura_version"] if job.get("obscura") else "Chromium " + (ctx.browser.version if ctx.browser else ver[1] if ver else "?"), viewport=VIEW, user_agent=ua.replace("Headless", ""))

        def wire(ctx, page):
            def on_request(r):
                # Only requests allowed onto the network belong in this list.
                if len(reqs) < 3000 and r.method in ("GET", "HEAD"):
                    reqs.append({"time": utc(), "method": r.method, "url": r.url[:2000], "type": r.resource_type})

            def on_response(r):
                responses.append(r)
                if r.request.is_navigation_request() and r.frame == page.main_frame:
                    h = r.headers
                    seen = next((x for x in reversed(guard.log) if x["host"].lower() == (urlsplit(r.url).hostname or "").lower() and x["decision"] == "allowed"), {})
                    refused[:] = [1] if "x-patrol-proxy" in h else []
                    if not refused:
                        tell("http", "HTTP %d%s from %s%s" % (r.status, ", goes on to " + h["location"][:200] if 300 <= r.status < 400 and h.get("location") else " " + r.status_text if r.status_text else "", r.url[:200], ", server " + seen["ip"] if seen.get("ip") and seen.get("route") != "demo" else ""), "ok" if r.status < 400 else "warn")
                    nav.append({"time": utc(), "method": r.request.method, "url": r.url, "status": r.status, "status_text": r.status_text, "location": h.get("location"), "type": "HTTP redirect" if 300 <= r.status < 400 and h.get("location") else "document"})

            def route(rt):
                r = rt.request
                why = None
                checking = job.get("window") and rec.get("bot_check", {}).get("open") and urlsplit(r.url).hostname == urlsplit(page.url).hostname  # the answer to the check itself
                if not re.match(r"(?:https?|data|blob|about):", r.url):
                    why = "scheme not allowed"
                elif r.method not in ("GET", "HEAD") and not (checking and r.is_navigation_request()):
                    why = "non-GET request disabled"
                elif r.resource_type in ("ping", "media"):
                    why = r.resource_type + " not loaded"
                if why:
                    blocked.append({"time": utc(), "url": r.url[:2000], "method": r.method, "reason": why})
                    rt.abort()
                else:
                    rt.continue_()
            ctx.route("**/*", route)
            page.on("request", on_request)
            page.on("response", on_response)
            page.on("requestfailed", lambda r: reqs.append({"time": utc(), "method": r.method, "url": r.url[:2000], "type": r.resource_type, "failed": r.failure}) if r.method in ("GET", "HEAD") else None)
            page.on("console", lambda m: len(console) < 200 and console.append({"type": m.type, "text": m.text[:500]}))
            page.on("dialog", lambda d: (console.append({"type": "dialog", "text": d.message[:500]}), d.dismiss()))
            page.on("download", lambda d: (blocked.append({"time": utc(), "url": d.url[:2000], "method": "GET", "reason": "download disabled"}), d.cancel()))
            page.on("framenavigated", lambda f: f == page.main_frame and f.url != "about:blank" and url_changes.append({"time": utc(), "url": f.url}))
            ctx.on("page", lambda q: q != page and (blocked.append({"time": utc(), "url": q.url[:2000], "method": "GET", "reason": "pop-up closed"}), q.close()))

        def load(ctx):
            nonlocal error
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            wire(ctx, page)
            try:
                page.goto(job["url"], wait_until="domcontentloaded", timeout=tmo)
            except Error as e:
                error = e.message
            return page

        page = load(ctx)
        if error and job["url"].lower().startswith("https://") and re.search(r"ERR_SSL_PROTOCOL|ERR_TUNNEL|CONNECTION_(?:REFUSED|RESET|CLOSED)", error):
            plain = "http://" + job["url"][8:]  # many throw-away websites have no encrypted service at all
            for _ in range(2):  # the browser's own error page can interrupt the first try
                page.wait_for_timeout(700)
                try:
                    page.goto(plain, wait_until="domcontentloaded", timeout=tmo)
                    rec["no_https"], error = error.splitlines()[0][:200], None
                    break
                except Error:
                    pass
        if error and "ERR_CERT" in error or error and "ERR_SSL" in error:
            rec["tls_error"] = re.search(r"ERR_\w+", error)[0]
            if "ERR_CERT" in error:  # record the bad certificate, then still preserve the page
                error = None
                ctx.close()
                shutil.rmtree(profile, ignore_errors=True)
                nav.clear(), responses.clear(), reqs.clear(), url_changes.clear()
                ctx = launch(True)
                page = load(ctx)
        loaded = not error or bool(nav) and "Timeout" in error
        if loaded:
            try:
                page.wait_for_load_state("networkidle", timeout=8000)
            except Error:
                pass
            page.wait_for_timeout(1200)  # let script and meta-refresh redirects happen
            rec["bot_check"] = {"open": True}
            if refused:
                rec["no_answer"] = True  # what the browser shows now is the message of our own proxy, not the website
                tell("page", "No answer from the website", "warn")
            else:
                tell("page", "The page is loaded: %s" % (page.title()[:120] or "no title"))
            waited = settle(page, 180 if job.get("window") else 25)
            rec.pop("bot_check")
            if waited != 0:
                rec["bot_check"] = {"passed": waited is not None, "seconds": waited, "window": bool(job.get("window"))}
                tell("page", "The bot check opened after %s seconds" % waited if waited is not None else "The page stays behind a bot check", "ok" if waited is not None else "warn")
                if waited:
                    try:
                        page.wait_for_load_state("networkidle", timeout=8000)
                    except Error:
                        pass
            try:
                page.wait_for_load_state("domcontentloaded", timeout=8000)
                h = page.evaluate("document.documentElement.scrollHeight")
                for y in range(0, min(h, 15000), 800):  # wake lazy images
                    page.evaluate("y => window.scrollTo(0, y)", y)
                    page.wait_for_timeout(80)
                page.evaluate("window.scrollTo(0, 0)")
                page.wait_for_timeout(400)
            except Error:
                pass
        rec["accessed_utc"] = utc()
        rec["final_url"] = page.url if page.url not in ("about:blank", "") and not page.url.startswith("chrome-error") else None
        docs = [n for n in nav if n["type"] == "document"]
        status = docs[-1]["status"] if docs else None
        nav_end, changes_end = len(nav), len(url_changes)

        def step(label, fn):
            try:
                return fn()
            except Exception as e:
                rec.setdefault("partial", []).append("%s: %s" % (label, str(e).splitlines()[0][:200]))

        def shots():
            save("viewport.png", page.screenshot(timeout=20000))
            h = min(page.evaluate("document.documentElement.scrollHeight") or VIEW["height"], 16000)
            if job.get("obscura") and h > VIEW["height"]:  # its picture memory is smaller: take as much of the page as fits
                for top in (h, 8000, 4000):
                    try:
                        return save("screenshot.png", page.screenshot(full_page=True, timeout=20000, clip={"x": 0, "y": 0, "width": VIEW["width"], "height": min(h, top)}))
                    except Error:
                        rec["cut_picture"] = True
                return save("screenshot.png", (out / "viewport.png").read_bytes())
            if h > VIEW["height"]:
                save("screenshot.png", page.screenshot(full_page=True, timeout=30000, clip={"x": 0, "y": 0, "width": VIEW["width"], "height": h}) if h == 16000 else page.screenshot(full_page=True, timeout=30000))
            else:
                save("screenshot.png", page.screenshot(timeout=20000))

        if loaded or rec["final_url"]:
            step("screenshot", shots)
            html = step("page source", page.content) or ""
            parts = []
            for f in page.frames[:15]:
                t = step("text", lambda: f.evaluate("document.body ? document.body.innerText : ''"))
                if t and t.strip():
                    parts.append(t if f == page.main_frame else "[frame %s]\n%s" % (f.url, t))
            text = "\n\n".join(parts)
            page_info = step("page details", lambda: page.evaluate(PAGE_JS)) or page_info
            save("page.html.txt", html)
            save("text.txt", text)

            def mhtml():
                save("page.mhtml", ctx.new_cdp_session(page).send("Page.captureSnapshot", {"format": "mhtml"})["data"])
            if not job.get("obscura"):  # it cannot write this format; the page, its files and the static copy are saved as always
                step("offline copy", mhtml)
            main = next((r for r in reversed(responses) if docs and r.url == docs[-1]["url"] and r.request.is_navigation_request()), None)
            if main:
                headers = step("headers", main.all_headers) or main.headers
                rec["response_headers"] = headers
                rec["tls"] = step("certificate", main.security_details)
                raw = step("response body", main.body)
                if raw is not None:
                    save("response_body.txt", raw[:MAX_FILE])
        clone = {"format": "patrol-clone-1", "pages": [], "files": {}, "redirects": {}}
        total, index, listed = 0, [], 0

        def keep():
            """Save what the page loaded. Called before every move to another page, because the browser then forgets it."""
            nonlocal total, listed
            batch, listed = responses[listed:1500], max(listed, len(responses))
            for r in batch:
                kind, link = r.request.resource_type, r.url.split("#")[0]
                item = {"url": r.url[:2000], "status": r.status, "type": kind, "mime": r.headers.get("content-type", ""), "headers": {k: v[:300] for k, v in list(r.headers.items())[:40]}, "file": clone["files"].get(link, {}).get("file")}
                index.append(item)
                if 300 <= r.status < 400 and r.headers.get("location"):
                    clone["redirects"][link] = urljoin(r.url, r.headers["location"]).split("#")[0]
                try:
                    part = kind == "document" and r.frame != page.main_frame
                except Exception:
                    part = False
                if (part or kind in ("stylesheet", "script", "image", "font", "fetch", "xhr")) and r.status == 200 and not item["file"] and sum(f.startswith("resources/") for f in files) < MAX_FILES and total < MAX_TOTAL and r.url.startswith("http"):
                    try:
                        r.request.timing  # noqa: B018 - raises when the request is gone
                        b = r.body()
                    except Exception:
                        continue
                    if 0 < len(b) <= MAX_FILE:
                        base = re.sub(r"\.{2,}", ".", re.sub(r"[^A-Za-z0-9_.-]", "_", urlsplit(r.url).path.rsplit("/", 1)[-1]))[-60:].strip(".") or "file"
                        item["file"] = "resources/%04d_%s.saved" % (len(index), base)  # .saved: a double click must not run it
                        save(item["file"], b)
                        clone["files"][link] = {"file": item["file"], "mime": item["mime"]}
                        total += len(b)
        keep()
        rec["cookies"] = [{k: c[k] for k in ("name", "domain", "secure", "httpOnly", "sameSite")} for c in (step("cookies", ctx.cookies) or [])]
        inside = {}
        if loaded or rec["final_url"]:
            inside = step("page internals", lambda: page.evaluate(details.INSIDE_JS)) or {}
            frozen = step("static copy", lambda: page.evaluate(details.STATIC_JS))
            if frozen:
                save("clone/main.html.saved", frozen)
                clone["pages"].append({"label": "Main page", "view": "computer", "url": rec["final_url"].split("#")[0], "file": "clone/main.html.saved", "title": page_info["title"]})
        more = bool(inside) and not job.get("quick") and not job.get("alone") and (status or 0) < 400 and time.monotonic() - began < 90
        linked, phone_text, seen_there = [], None, []

        def look(name):
            seen_there.append((name, page.evaluate(PAGE_JS), page.evaluate("document.body ? document.body.innerText : ''"), page.url))
        if more:  # linked pages of the same website
            most = max(1, min(details.MOST_PAGES, int(job.get("pages") or details.MAX_PAGES)))
            until = time.monotonic() + max(details.PAGE_BUDGET, most * details.SECONDS_EACH)
            came, trail = {}, [{"from": rec["final_url"], "to": l["href"][:500], "text": l["text"][:80]} for l in page_info["links"][:400]]
            seen = {rec["final_url"].split("#")[0].rstrip("/")}
            todo, n = details.choose(page_info["links"], rec["final_url"], job["scope"], seen), 0
            came.update({link: rec["final_url"] for _, link in todo})
            while todo and n < most:
                (label, link), n = todo.pop(0), n + 1
                if time.monotonic() > until - 2:
                    linked.append({"label": label, "url": link, "error": "Not opened: the time for linked pages was used up", "from": came.get(link)})
                    continue
                x = step("linked page", lambda: details.visit(page, label, link, until, keep, save, n, [*job["scope"], urlsplit(rec["final_url"]).hostname], look))
                if x:
                    x["from"], out_links = came.get(link), x.pop("links", [])
                    trail += [{"from": x["url"], "to": l["href"][:500], "text": l["text"][:80]} for l in out_links]
                    new = details.choose(out_links, rec["final_url"], job["scope"], seen)  # then the pages these lead to
                    came.update({a: x["url"] for _, a in new})
                    todo += new
                    linked.append(x)
                    if x.get("file"):
                        clone["pages"].append({"label": label, "view": "computer", "url": x["url"].split("#")[0], "file": x["file"], "title": x["title"]})
                        if x["asked"] != x["url"].split("#")[0]:
                            clone["redirects"][x["asked"]] = x["url"].split("#")[0]
        ctx.close()
        rec["linked_pages"] = linked
        rec["linked_left"] = len(todo) if more else 0
        if more:  # every link that was seen, each once, with the page it stands on
            rec["not_opened"] = [link for _, link in todo[:2000]]
            rec["link_trail"] = list({(l["from"].split("#")[0], l["to"].split("#")[0]): l for l in reversed(trail) if l["to"].startswith("http")}.values())[::-1][:4000]
        kept_nav, kept_changes = nav[:nav_end], url_changes[:changes_end]
        if more and not job.get("obscura") and time.monotonic() - began < 240 + (job.get("pages") or 0) * details.SECONDS_EACH:  # first visit again, as a phone: some fraud sites show their real page only there
            shutil.rmtree(profile, ignore_errors=True)

            def as_phone():
                nonlocal page, error, phone_text
                before, error = error, None
                pc = launch(bool(rec["tls_error"]), details.PHONE_UA % (ver[1] if ver else "130.0.0.0"))
                try:
                    page = load(pc)
                    page.wait_for_timeout(1500)
                    settle(page, 12)
                    phone_text = page.evaluate("document.body ? document.body.innerText : ''")
                    save("pages/phone.png", page.screenshot(full_page=page.evaluate("document.documentElement.scrollHeight") < 12000, timeout=15000))
                    save("pages/phone.txt", phone_text)
                    look("On a phone")
                    keep()
                    save("clone/phone.html.saved", page.evaluate(details.STATIC_JS))
                    clone["pages"].append({"label": "Main page on a phone", "view": "phone", "url": page.url.split("#")[0], "file": "clone/phone.html.saved", "title": page.title()[:200]})
                    same = details.alike(text, phone_text)
                    rec["phone_view"] = {"url": page.url, "title": page.title()[:200], "same_text": round(same, 2), "same_host": urlsplit(page.url).hostname == urlsplit(rec["final_url"]).hostname, "different": (len(phone_text.strip()) >= 200 or bool(page.query_selector("input"))) and same < .6 and page.title() != page_info["title"] or urlsplit(page.url).hostname != urlsplit(rec["final_url"]).hostname, "shot": "pages/phone.png", "text": "pages/phone.txt"}
                finally:
                    error = before
                    pc.close()
            step("phone view", as_phone)
    shutil.rmtree(profile, ignore_errors=True)

    final = rec["final_url"] or job["url"]
    analysis = elements(page_info, text, final)
    for name, info, words, link in seen_there:  # add only what the main page did not already show
        x = elements(info, words, link)
        if "polic" in str(name).lower():  # every privacy policy speaks of verifying an identity; that is no pressure on the visitor
            x["claims"] = [i for i in x["claims"] if i["claim"] not in ("Urgency or threat", "KYC or verification pressure")]
        for kind, same in (("forms", lambda i: (i["kind"], i["sends_to"], tuple(i["fields"]))), ("contacts", lambda i: (i["type"], i["value"])), ("claims", lambda i: i["claim"])):
            known = {same(i) for i in analysis[kind]}
            analysis[kind] += [{**i, "page": name} for i in x[kind] if same(i) not in known]
    outcome, detail = judge(status, error, text, page_info["title"], final, job["url"], guard.log, analysis, headers)
    host = (urlsplit(final).hostname or "").lower()
    if guard.asked.get(host, (None, ""))[0]:
        rec["name_found_by"] = guard.asked[host][1]
        tell("http", "The name service of this connection does not know %s, %s does. The website may be blocked by the internet provider." % (host, guard.asked[host][1]), "warn")
    if host and host not in guard.demo and rules.looks_like_domain(host) and not job.get("archive"):
        rec["registration"] = rdap(rules.registrable(host), port)
        exp = rec["registration"].get("expires")
        if outcome == "dns_failure" and (rec["registration"].get("error") == "not registered"):
            detail += " The domain is not registered (or its registration has lapsed)."
        elif outcome in ("dns_failure", "page_unavailable") and exp and exp[:19] < utc()[:19]:
            outcome, detail = "domain_expired", "The registration expired on %s." % exp[:10]
    if more:
        base, got = urlsplit(final), []
        for name, kind, path in (("robots.txt", "text/plain", "/robots.txt"), ("security.txt", "text/plain", "/.well-known/security.txt"), ("sitemap.xml", "xml", "/sitemap.xml"), ("icon", "", inside.get("icon") or "/favicon.ico")):
            link = urljoin("%s://%s" % (base.scheme, base.netloc), path)
            x = details.fetch(link, port, 1_000_000) if link.startswith("http") else None
            if x and x[0] == 200 and x[2] and (kind in x[1] if kind else x[1].startswith("image/") or path != "/favicon.ico"):
                fn = "resources/site_%s.saved" % name
                save(fn, x[2])
                got.append({"name": name, "url": link, "file": fn, "size": len(x[2]), **({"sha256": details.sha(x[2]), "icon_hash": details.murmur(x[2])} if name == "icon" else {"text": x[2][:3000].decode("utf-8", "replace")})})
                clone["files"].setdefault(link, {"file": fn, "mime": x[1]})
        rec["site_files"] = got
    server.shutdown()
    nav, url_changes = kept_nav, kept_changes
    own = rules.registrable(host) if host else ""
    scripts = [(out / f).read_bytes()[:400_000].decode("utf-8", "replace") for f, k in ((i["file"], i["type"]) for i in index) if f and k == "script"][:40]
    code = html + "\n".join(scripts)
    rec["inside"] = {**{k: v for k, v in inside.items() if k not in ("shape", "icon")}, "script_signs": [k for k, rx in pagecheck.JS.items() if re.search(rx, code, re.I)], "app_files": details.app_files(page_info["links"], [r["url"] for r in reqs]),
                     **details.scan(html, scripts, headers, rec.get("cookies", []), [r["url"] for r in reqs]), "servers": details.servers(guard.log, reqs, own),
                     "fingerprints": {"page_source_sha256": details.sha(html), "visible_text_sha256": details.sha(" ".join(text.split())), "structure_sha256": details.sha(inside["shape"])} if inside.get("shape") else {}} if html else {}
    rec["clone"] = {"pages": len(clone["pages"]), "files": len(clone["files"])}
    last_doc = docs[-1]["url"].split("#")[0] if docs else None
    rec.update(outcome=outcome, detail=detail, http_status=None if rec.get("no_answer") else status,  # an answer of our own proxy is no answer of the website
                scheme=urlsplit(final).scheme.upper(), title=page_info["title"],
               navigation=nav, browser_url_changes=[u for u in url_changes if u["url"].split("#")[0] not in {n["url"].split("#")[0] for n in nav} or "#" in u["url"]],
               redirect_count=sum(n["type"] == "HTTP redirect" for n in nav), script_redirects=max(0, len(docs) - 1), last_document=last_doc,
               left_approved_scope=not any(host == s or host.endswith("." + s) for s in job["scope"]),
               server_ips=sorted({x["ip"] for x in guard.log if x["decision"] == "allowed" and x["host"].lower() == host}),
               analysis=analysis, page={k: page_info[k] for k in ("title", "meta", "links", "images", "frames", "scripts")}, blocked_requests=blocked, console=console, finished_utc=utc())
    rec.get("no_answer") or tell("page", "%d requests, %d forms, %d contact details, %d suspicious claims" % (len(reqs), len(analysis["forms"]), len(analysis["contacts"]), len(analysis["claims"])))
    tell("result", detail, "ok" if outcome == "ok" else "warn")
    save("requests.json", json.dumps({"requests": reqs, "responses": index}, ensure_ascii=False, indent=1))
    save("clone.json", json.dumps(clone, ensure_ascii=False, indent=1))
    save("network.json", json.dumps(guard.log, ensure_ascii=False, indent=1))
    save("capture.json", json.dumps(rec, ensure_ascii=False, indent=1))
    (out / "manifest.json").write_text(json.dumps({"files": files}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    from app.workers import watch
    watch.start()
    try:
        capture(json.load(sys.stdin))
        print(json.dumps({"ok": True}))
    except ImportError as e:
        print(json.dumps({"ok": False, "error": "The capture browser is not installed yet (%s). Open Setup." % e.name}))
    except Exception as e:
        print(json.dumps({"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:600])}))
