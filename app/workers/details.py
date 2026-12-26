"""Everything a capture records beyond the main page: page internals, linked pages, the phone view, the site's own
information files, and the static copy that can be opened offline later. Reading only: no form is sent, no file is downloaded."""
import hashlib
import re
import time
import urllib.error
import urllib.request
from urllib.parse import urljoin, urlsplit

from .. import rules

PHONE = {"width": 390, "height": 844}
PHONE_UA = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/%s Mobile Safari/537.36"
APP_FILE = r"\.(?:apk|xapk|apks|aab|ipa|exe|msi|bat|cmd|scr|vbs|ps1|jar|dmg|pkg|zip|rar|7z|iso|mobileconfig)$"
WANT = [("Contact", r"contact|support|help|customer.?care"), ("Payment", r"\bpay|payment|checkout|deposit|recharge|\bcart\b|wallet"), ("Login or sign-up", r"log-?in|sign-?in|sign-?up|register|account"),
        ("About", r"about|company|who-?we|our-?team"), ("Terms and policies", r"terms|privacy|refund|polic|condition|shipping|disclaimer"), ("Products or offers", r"product|shop|plans?\b|offer|scheme|invest|course|jobs?\b|service")]
AVOID = r"log-?out|sign-?out|delete|remove|unsubscribe|cancel|add-?_?to-?_?cart|action=|token=|confirm|activate|vote|download|" + APP_FILE
OTHER_FILE = r"\.(?:pdf|docx?|xlsx?|pptx?|csv|png|jpe?g|gif|webp|svg|ico|mp[34]|webm|mov|avi|css|js|json|xml|txt|rss|woff2?)$"
MAX_PAGES, PAGE_BUDGET = 20, 140  # linked pages, and the seconds they may take together
MOST_PAGES, SECONDS_EACH = 80, 9  # when a person asks for more

INSIDE_JS = r"""() => {
 const cut = (s, n) => (s || '').replace(/\s+/g, ' ').trim().slice(0, n), hidden = [], seen = new Set(), notes = [];
 for (const e of [...document.body.querySelectorAll('*')].slice(0, 6000)) {
  if (/^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE|OPTION|SVG|HEAD)$/i.test(e.tagName) || hidden.length >= 40) continue;
  const own = cut([...e.childNodes].filter(n => n.nodeType === 3).map(n => n.data).join(' '), 300);
  if (own.length < 4 || seen.has(own)) continue;
  const s = getComputedStyle(e), b = e.getBoundingClientRect();
  const why = s.display === 'none' || !e.getClientRects().length ? 'not displayed' : s.visibility === 'hidden' ? 'invisible' : +s.opacity === 0 ? 'fully transparent' : parseFloat(s.fontSize) < 2 ? 'tiny letters' : b.right < 0 || b.bottom + scrollY < 0 ? 'outside the page' : '';
  if (why) { seen.add(own); hidden.push({text: own, why}); }
 }
 const w = document.createTreeWalker(document, NodeFilter.SHOW_COMMENT);
 while (notes.length < 40 && w.nextNode()) { const t = cut(w.currentNode.data, 300); if (t.length > 3) notes.push(t); }
 const names = s => { try { return Object.keys(s).slice(0, 60); } catch (e) { return []; } };
 let local = [], session = [];
 try { local = names(localStorage); session = names(sessionStorage); } catch (e) {}
 return {hidden, comments: notes, local_storage: local, session_storage: session,
  refresh: [...document.querySelectorAll('meta[http-equiv=refresh i]')].map(m => m.content).slice(0, 5),
  icon: (document.querySelector('link[rel~=icon i]') || {}).href || '', hidden_fields: [...document.querySelectorAll('input[type=hidden]')].slice(0, 60).map(i => [i.name || i.id, (i.value || '').slice(0, 200)]),
  shape: [...document.querySelectorAll('*')].slice(0, 4000).map(e => e.tagName).join(' '), elements: document.querySelectorAll('*').length}}"""

# Freeze the page as it was shown: no script, no automatic loading, styles written out.
STATIC_JS = r"""() => {
 const q = s => [...document.querySelectorAll(s)], quiet = f => { try { f(); } catch (e) {} };
 for (const c of q('canvas')) quiet(() => { const i = document.createElement('img'); i.src = c.toDataURL(); i.width = c.width; i.height = c.height; i.className = c.className; i.style.cssText = c.style.cssText; c.replaceWith(i); });
 for (const s of q('style')) quiet(() => { if (s.sheet && s.sheet.cssRules.length && !s.textContent.trim()) s.textContent = [...s.sheet.cssRules].map(r => r.cssText).join('\n'); });
 for (const s of document.adoptedStyleSheets || []) quiet(() => { const e = document.createElement('style'); e.textContent = [...s.cssRules].map(r => r.cssText).join('\n'); document.head.append(e); });
 for (const e of q('*')) if (e.shadowRoot) quiet(() => { const t = document.createElement('template'); t.setAttribute('shadowrootmode', 'open'); t.innerHTML = e.shadowRoot.innerHTML; e.prepend(t); });
 for (const i of q('img')) { if (i.currentSrc) i.src = i.currentSrc; i.removeAttribute('srcset'); i.removeAttribute('loading'); }
 for (const e of q('script,noscript,picture > source,object,embed,link[rel=preload],link[rel=modulepreload],link[rel=prefetch],link[rel=manifest],meta[http-equiv=refresh i],meta[http-equiv="content-security-policy" i]')) e.remove();
 for (const e of q('*')) for (const a of [...e.attributes]) if (/^on/i.test(a.name) || a.name === 'target' || a.name === 'ping') e.removeAttribute(a.name);
 return '<!doctype html>\n' + document.documentElement.outerHTML; }"""

TRACKERS = [("Google Analytics", r"\bUA-\d{4,10}-\d{1,3}\b"), ("Google Analytics", r"\bG-[A-Z0-9]{8,12}\b"), ("Google Tag Manager", r"\bGTM-[A-Z0-9]{5,9}\b"), ("Google Ads", r"\bAW-\d{8,12}\b"), ("Google AdSense", r"\bca-pub-\d{10,18}\b"),
            ("Facebook Pixel", r"fbq\(\s*['\"]init['\"]\s*,\s*['\"](\d{10,18})"), ("Microsoft Clarity", r"clarity\.ms/tag/(\w{8,12})"), ("Hotjar", r"hjid\s*[:=]\s*(\d{5,9})"), ("Yandex Metrica", r"\bym\(\s*(\d{6,10})"), ("Tawk.to chat", r"embed\.tawk\.to/([0-9a-f]{24})"),
            ("Crisp chat", r"CRISP_WEBSITE_ID\s*=\s*['\"]([0-9a-f-]{36})"), ("LiveChat", r"__lc\.license\s*=\s*(\d{5,10})"), ("Telegram bot", r"api\.telegram\.org/bot(\d{6,12}):"), ("Google Maps key", r"\bAIza[\w-]{35}\b"), ("Razorpay key", r"\brzp_(?:live|test)_\w{10,20}\b")]
TECH = [("WordPress", r"/wp-(?:content|includes)/"), ("WooCommerce", r"woocommerce"), ("Shopify", r"cdn\.shopify\.com|myshopify\.com"), ("Magento", r"/static/version\d+/|Mage\.Cookies"), ("Wix", r"static\.wixstatic\.com"), ("Webflow", r"assets\.website-files\.com|data-wf-site"),
        ("Blogger", r"blogger\.com/static|blogspot\.com/feeds"), ("Next.js", r"/_next/static/"), ("Nuxt", r"/_nuxt/"), ("React", r"react(?:-dom)?(?:\.production)?(?:\.min)?\.js|data-reactroot"), ("Vue", r"vue(?:\.runtime)?(?:\.global)?(?:\.prod)?(?:\.min)?\.js|data-v-[0-9a-f]{8}"), ("Angular", r"ng-version="),
        ("jQuery", r"jquery[.-][\w.-]*js"), ("Bootstrap", r"bootstrap(?:\.bundle)?(?:\.min)?\.(?:css|js)"), ("Laravel", r"laravel_session|XSRF-TOKEN"), ("PHP", r"PHPSESSID|\.php\b"), ("ASP.NET", r"ASP\.NET|__VIEWSTATE"), ("HTTrack copy of another website", r"Mirrored from |HTTrack Website Copier"), ("SingleFile copy of another website", r"Page saved with SingleFile")]
GUARDS = ["strict-transport-security", "content-security-policy", "x-frame-options", "x-content-type-options", "referrer-policy"]


def sha(b):
    return hashlib.sha256(b if isinstance(b, bytes) else b.encode("utf-8", "replace")).hexdigest()


def murmur(data):
    """MurmurHash3 of the base64 icon, as public internet scanners list it, so the icon can be searched there."""
    import base64
    d = base64.encodebytes(data)
    h, m = 0, 0xFFFFFFFF

    def mix(k):
        k = k * 0xCC9E2D51 & m
        return ((k << 15 | k >> 17) & m) * 0x1B873593 & m
    n = len(d) // 4 * 4
    for i in range(0, n, 4):
        h ^= mix(int.from_bytes(d[i:i + 4], "little"))
        h = ((h << 13 | h >> 19) & m) * 5 + 0xE6546B64 & m
    if d[n:]:
        h ^= mix(int.from_bytes(d[n:], "little"))
    h ^= len(d)
    for k, s in ((0x85EBCA6B, 16), (0xC2B2AE35, 13)):
        h = (h ^ h >> s) * k & m
    h ^= h >> 16
    return h - 2 ** 32 if h > 2 ** 31 else h


def scan(html, scripts, headers, cookies, urls):
    """Trackers and software, each with the place it was seen in."""
    own = html + "\n" + "\n".join(scripts)
    ids, soft = [], {}
    for name, rx in TRACKERS:
        for m in re.finditer(rx, own):
            v = m[1] if m.re.groups else m[0]
            if (name, v) not in ids and len(ids) < 40:
                ids.append((name, v))
    where = [("page source", html[:1_500_000]), ("addresses loaded", "\n".join(urls)), ("cookies", " ".join(c["name"] for c in cookies)), ("answer headers", "\n".join("%s: %s" % x for x in headers.items()))]
    for name, rx in TECH:
        w = next((w for w, t in where if re.search(rx, t, re.I)), None)
        if w:
            soft[name] = w
    low = {k.lower(): v for k, v in headers.items()}
    for k in ("server", "x-powered-by", "x-generator", "via"):
        if low.get(k):
            soft[low[k][:80]] = "header " + k
    g = re.search(r"""(?is)<meta[^>]+name=["']?generator["']?[^>]+content=["']([^"']{2,80})""", html)
    if g:
        soft[g[1]] = "generator tag"
    return {"trackers": [{"service": a, "id": b} for a, b in ids], "software": [{"name": k, "seen_in": v} for k, v in list(soft.items())[:40]], "missing_protection": [g for g in GUARDS if headers and g not in low]}


def fetch(url, port, limit):
    """One small file, through the guarded proxy. Returns (status, type, bytes) or None."""
    op = urllib.request.build_opener(urllib.request.ProxyHandler({"http": "http://127.0.0.1:%d" % port, "https": "http://127.0.0.1:%d" % port}))
    try:
        with op.open(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "*/*"}), timeout=8) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read(limit)
    except (urllib.error.URLError, OSError, ValueError):
        return None


def choose(links, final_url, scope, seen=None):
    """Same-site pages worth keeping: first those that say most (contact, payment, login), then the others in the order of the page.
    Addresses that could change something are left alone."""
    out, seen, here = [], seen if seen is not None else {final_url.split("#")[0].rstrip("/")}, (urlsplit(final_url).hostname or "").lower()
    inside = lambda h: any(h == s or h.endswith("." + s) for s in [*scope, here])
    fit = []
    for l in links:
        try:
            u = urlsplit(l["href"])
            host = (u.hostname or "").lower()
        except ValueError:
            continue
        url = l["href"].split("#")[0]
        if u.scheme in ("http", "https") and inside(host) and not re.search(AVOID, url, re.I) and len(url) <= 500 and not re.search(OTHER_FILE, u.path, re.I):
            fit.append((url, u.path.rsplit("/", 2)[-2 if u.path.endswith("/") else -1][:40] + " " + (l["text"] if len(l["text"]) <= 40 else ""), l["text"]))
    for label, rx in WANT + [("", "")]:
        n = 0
        for url, words, text in fit:
            if url.rstrip("/") in seen or not re.search(rx, words, re.I):
                continue
            seen.add(url.rstrip("/"))
            out.append((label or re.sub(r"\s+", " ", text).strip()[:40] or "Linked page", url))
            n += 1
            if label and n == 2:  # not ten product pages before the contact page
                break
    return out


def app_files(links, urls):
    out = {}
    for u, t in [(l["href"], l["text"]) for l in links] + [(u, "") for u in urls]:
        if u.startswith("http") and re.search(APP_FILE, urlsplit(u).path, re.I):
            out.setdefault(u[:1000], t)
    return [{"url": u, "text": t} for u, t in list(out.items())[:30]]


def alike(a, b):
    a, b = set(re.findall(r"\w{3,}", a.lower())), set(re.findall(r"\w{3,}", b.lower()))
    return len(a & b) / len(a | b) if a | b else 1.0


def servers(log, reqs, own):
    """Every other server the page contacted: how often, and at which address."""
    ips, out = {}, {}
    for x in log:
        if x["decision"] == "allowed":
            ips.setdefault(x["host"].lower(), x["ip"])
    for r in reqs:
        h = (urlsplit(r["url"]).hostname or "").lower()
        if h and "failed" not in r:
            o = out.setdefault(h, {"host": h, "ip": ips.get(h, ""), "requests": 0, "types": [], "own": rules.registrable(h) == own})
            o["requests"] += 1
            if r["type"] not in o["types"]:
                o["types"].append(r["type"])
    return sorted(out.values(), key=lambda o: (o["own"], -o["requests"]))[:80]


def visit(page, label, url, until, keep, save, n, scope, look):
    """Open one linked page, keep its picture, text and static copy."""
    t = time.monotonic()
    try:
        r = page.goto(url, wait_until="domcontentloaded", timeout=min(18000, max(1000, int((until - t) * 1000))))
    except Exception as e:
        return {"label": label, "url": url, "error": str(e).splitlines()[0][:200]}
    try:
        page.wait_for_load_state("networkidle", timeout=3000)
    except Exception:
        pass
    host = (urlsplit(page.url).hostname or "").lower()
    if not any(host == s or host.endswith("." + s) for s in scope):
        return {"label": label, "url": url, "error": "Leads to another website: " + page.url[:300]}
    out = {"label": label, "url": page.url, "asked": url, "title": page.title()[:200], "status": r.status if r else None, "shot": "pages/%02d.png" % n, "text": "pages/%02d.txt" % n}
    try:
        picture = page.screenshot(full_page=page.evaluate("document.documentElement.scrollHeight") < 12000, timeout=15000)
    except Exception:  # too tall for the small browser: what the visitor sees first
        picture = page.screenshot(timeout=15000)
    save(out["shot"], picture)
    save(out["text"], page.evaluate("document.body ? document.body.innerText : ''"))
    look(label)
    keep()
    out["links"] = page.evaluate("() => [...document.querySelectorAll('a[href]')].slice(0, 300).map(a => ({text: (a.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 120), href: a.href}))")
    out["file"] = "clone/%02d.html.saved" % n
    save(out["file"], page.evaluate(STATIC_JS))
    return out
