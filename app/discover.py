"""Find out by itself how a new reference website is asked about a domain or an IP address.

Order: 1. the pasted address already contains a domain or IP address: that is the pattern. 2. What the website declares:
api-catalog (RFC 9727), OpenAPI or Swagger files, OpenSearch, its search form. 3. Example addresses in its API pages.
4. A few usual patterns. Every candidate is tried with a known name and with an invented one; it counts only when the answer
to the known name brings something the invented one does not. What the invented one shows is page decoration and is ignored later.
"""
import html
import json
import re
import time
from urllib.parse import quote, unquote, urlencode, urljoin, urlsplit

from . import net, refs, rules
from .net import Failed

TRY = {"domain": ["iana.org", "wikipedia.org", "example.com"], "ip": ["1.1.1.1", "8.8.8.8"]}
FAKE = {"domain": "zq7x1k9-no-such-name.com", "ip": "192.88.99.77"}
DOCS = re.compile(r"(?i)api|develop|docs|swagger|openapi")
SPOTS = ["/.well-known/api-catalog", "/openapi.json", "/swagger.json", "/api/openapi.json", "/api/swagger.json", "/v3/api-docs", "/swagger/v1/swagger.json", "/api-docs", "/api/docs", "/docs/api", "/api", "/api-documentation"]
USUAL = {"domain": ["/api/v1/domain/{q}", "/api/domain/{q}", "/api/v1/domains/{q}", "/domain/{q}", "/subdomain/{q}", "/subdomains/{q}", "/whois/{q}", "/host/{q}", "/lookup/{q}", "/?domain={q}", "/?host={q}", "/api/?q={q}", "/search?q={q}", "/?q={q}"], "ip": ["/api/v1/ip/{q}", "/api/ip/{q}", "/ip/{q}", "/sameip/{q}", "/reverseip/{q}", "/host/{q}", "/{q}", "/?ip={q}"]}
PARAM = {"domain": re.compile(r"(?i)^(?:domain|domain_?name|host|host_?name|fqdn|q|query|search|indicator|ioc|target|name)$"), "ip": re.compile(r"(?i)^(?:ip|ip_?addr(?:ess)?|address|ipv4)$")}
MARK = re.compile(r"(?i)\{(domain(?:_?name)?|host(?:_?name)?|fqdn|ip(?:_?addr(?:ess)?)?|query|q|indicator|ioc|target)\}|<(domain|host(?:name)?|ip)>|\[(domain|host(?:name)?|ip)\]|:(domain|hostname|ip)\b|%s|\$\{?(domain|host|ip)\}?")
HEADS = ["X-API-Key", "Authorization", "API-Key", "apikey"]
BAD = re.compile(r"(?i)^(?:is_?)?(?:malicious|phish(?:ing|y)?|suspicious|blacklisted|blocklisted|listed|spam(?:mer)?|malware|scam|fraud|threat)(?:_?(?:score|count|votes))?$")
FIRST, LAST = re.compile(r"(?i)first|created|start|not_?before|registered"), re.compile(r"(?i)last|date|time|end|seen|updated|resolved")
BUDGET = 60


def asker(a):
    def make(v):
        q = quote(v, safe="")
        body = a["body"].replace("{q}", json.dumps(v)[1:-1] if a.get("type") == "json" else q).encode() if a.get("body") else None
        return a["url"].replace("{q}", q), body, {"Content-Type": "application/json" if a.get("type") == "json" else "application/x-www-form-urlencoded"} if body else {}
    return make


def reader(a, site):
    skip = set(a.get("noise") or []) | {rules.registrable(urlsplit(a["url"]).hostname or ""), rules.registrable(urlsplit(site).hostname or "")}
    return lambda b, v: [f for f in harvest(b, v) if f.get("d") == v or rules.registrable(f.get("d") or "") not in skip]


# ---- reading an unknown answer ----

def harvest(body, v):
    text = body.decode("utf-8", "replace").strip()
    asked_ip = refs.is_ip(v)
    if text[:1] in "[{":
        try:
            data = [json.loads(text)]
        except ValueError:
            try:
                data = [json.loads(l) for l in text.splitlines() if l.strip()]
            except ValueError:
                data = None
        if data is not None:
            out = []
            walk(data, v, asked_ip, out)
            return tidy(out)
    if re.search(r"(?i)<html|<!doctype|<body", text[:3000]):
        text = re.sub(r"(?is)<(script|style|head|nav|footer|header)\b.*?</\1>", " ", text)
        parts = re.findall(r"(?is)<tr\b.*?</tr>", text) or re.findall(r"(?is)<li\b.*?</li>", text) or [text]
        parts = [html.unescape(re.sub(r"<[^>]+>", " ", p)) for p in parts]
    else:
        parts = text.splitlines()
    return tidy([f for p in parts[:3000] for f in line(p, v, asked_ip)])


def tidy(out):
    return [f for n, f in enumerate(out) if f not in out[:n]][:800] if len(out) < 1500 else out[:800]


def words(t):
    toks = re.split(r"[\s,;|\"'<>()\[\]]+", t)
    names = [n for x in toks if "." in x and (n := refs.name(re.sub(r"^\w+://", "", x).split("/")[0].split(":")[0]))]
    ips = [x for x in toks if re.fullmatch(r"\d+(?:\.\d+){3}", x) and refs.is_ip(x)]
    dates = re.findall(r"(?:19|20)\d\d-\d\d-\d\d", t)
    return list(dict.fromkeys(names)), list(dict.fromkeys(ips)), sorted(dates)


def relate(names, ips, first, last, v, asked_ip):
    out, own = [], lambda n: n == v or n.endswith("." + v)
    if asked_ip:
        at = v if not ips or v in ips else ips[0]  # a list of a whole network names the address of each row
        return [refs.F("ip", d=n, ip=at, first=first, last=last) for n in names]
    out += [refs.F("ip", d=next((n for n in names if own(n)), v), ip=i, first=first, last=last) for i in ips if not names or any(own(n) for n in names)]
    out += [refs.F("sub" if own(n) else "seen", d=n, first=first, last=last) for n in names if n != v]
    return out


def line(t, v, asked_ip):
    names, ips, dates = words(t)
    return relate(names, ips, dates[0] if len(dates) > 1 else "", dates[-1] if dates else "", v, asked_ip)


def walk(x, v, asked_ip, out, depth=0, key=""):
    if depth > 12 or len(out) > 1400:
        return
    if isinstance(x, list):
        if x and all(isinstance(i, str) for i in x):
            for i in x[:500]:
                out += relate(*words(i)[:2], "", "", v, asked_ip)
        else:
            for i in x[:1000]:
                walk(i, v, asked_ip, out, depth + 1, key)
    elif isinstance(x, dict):
        names, ips, first, last = [], [], "", ""
        for k, y in x.items():
            if isinstance(y, (str, int, float)) and not isinstance(y, bool):
                d = refs.day(y) if FIRST.search(k) or LAST.search(k) else ""
                if d and FIRST.search(k):
                    first = d
                elif d:
                    last = d
                elif isinstance(y, str) and len(y) < 400:
                    a, b, _ = words(y)
                    names += a
                    ips += b
            if BAD.match(k) and (y is True or isinstance(y, (int, float)) and not isinstance(y, bool) and y > 0 or isinstance(y, str) and y.lower() in ("true", "yes", "malicious", "phishing", "listed")):
                out.append(refs.F("verdict", d=v, bad=True, text="%s: %s" % (k.replace("_", " "), y)))
        out += relate(list(dict.fromkeys(names)), list(dict.fromkeys(ips)), first, last, v, asked_ip)
        for k, y in x.items():
            if isinstance(y, (dict, list)):
                walk(y, v, asked_ip, out, depth + 1, k)


# ---- finding the way in ----

class Search:
    def __init__(self, address, key, example):
        address = str(address or "").strip()
        if address and "://" not in address:
            address = "https://" + address
        u = urlsplit(address)
        if u.scheme == "http":
            address, u = "https" + address[4:], urlsplit("https" + address[4:])
        if not u.hostname or "." not in u.hostname:
            raise Failed("That is not a website address.", "Enter it like https://www.example.org, or paste the address of a result page there.")
        self.address, self.host, self.base, self.key = address, u.hostname, "https://" + u.netloc, str(key or "").strip()
        self.example = {"ip" if refs.is_ip(example) else "domain": example} if example else {}
        self.end, self.tries, self.needs_key, self.blocked, self.auth, self.seen, self.last = time.time() + BUDGET, [], False, False, None, {}, None

    def get(self, url, headers=None, data=None, wait=12):
        k = (url, json.dumps(headers or {}, sort_keys=True), data)
        if k in self.seen:
            return self.seen[k]
        if time.time() > self.end:
            raise Failed("The search for a way in took too long.", "Paste the address of a result page of this website, containing a domain name.")
        try:
            r = net.fetch(url, headers, data, timeout=wait, auth=tuple(headers or ()) if self.key else ())
        except Failed as e:
            self.last = e
            r = (0, {}, b"", url)
        self.seen[k] = r
        if r[0] in (403, 503) and re.search(rb"(?i)just a moment|cf-chl|captcha|attention required", r[2][:4000]):
            self.blocked = True
        return r

    def note(self, url, what):
        self.tries.append({"address": url.replace(self.key, "...") if self.key else url, "result": what})

    def known(self, kind):
        return ([self.example[kind]] if kind in self.example else []) + TRY[kind]

    def ways(self):
        """How the key may be sent: what the website declared first, then the usual headers."""
        if not self.key:
            return [None]
        if self.auth:
            return [self.auth]
        return [("head", h, "Bearer %s" if h == "Authorization" else "%s") for h in HEADS] + [("param", p) for p in ("apikey", "key", "api_key")]

    def attempt(self, kind, a, why):
        """Try one pattern. Returns the finished question or None."""
        first = asker(a)
        for w in self.ways():
            def go(v):
                url, body, heads = first(v)
                if w and w[0] == "head":
                    heads = {**heads, w[1]: w[2] % self.key}
                elif w:
                    url += ("&" if "?" in url else "?") + w[1] + "=" + quote(self.key, safe="")
                return self.get(url, heads, body)
            for v in self.known(kind)[:3]:
                code, head, body, _ = go(v)
                text = body[:2000].decode("utf-8", "replace")
                if code in (401, 402, 403) or code in (200, 400) and re.search(r"(?i)\b(?:api|auth)[ _-]?key\b|unauthori[sz]ed|authentication required", text) and len(body) < 1000:
                    self.needs_key = self.needs_key or not self.blocked
                    break
                if code != 200:
                    self.note(a["url"], "code %d" % code if code else self.last.error if self.last else "no answer")
                    if code in (0, 404, 405):
                        return None
                    continue
                fake = go(FAKE[kind])
                if fake[0] in (0, 429) or fake[0] >= 500:  # without the comparison an advertisement would pass for a result
                    self.note(a["url"], "answered, but the comparison with an invented name was refused (code %d)" % fake[0])
                    return None
                noise = {f["d"] for f in harvest(fake[2], FAKE[kind]) if f.get("d") and f["d"] != FAKE[kind]} if fake[0] == 200 else set()
                noise = sorted({rules.registrable(d) for d in noise})[:300]
                got = reader({**a, "noise": noise}, self.base)(body, v)
                if any(f["k"] in ("ip", "sub", "verdict", "nsh", "cert") for f in got) or len(got) > 2:
                    if w:
                        self.auth = w
                    self.note(a["url"], "works, %d result(s)" % len(got))
                    return {**a, "noise": noise, "example": v, "found": len(got), "sample": [refs.say(f) for f in got[:5]], "how": why}
                self.note(a["url"], "answered, but nothing about %s could be read" % v)
        return None

    # what may contain the way in

    def pattern(self):
        """The pasted address itself: with a mark such as {domain}, or with a real domain or IP address in it."""
        u = unquote(self.address)
        m = MARK.search(u)
        if m:
            return [("ip" if "ip" in m[0].lower() else "domain", u[:m.start()] + "{q}" + u[m.end():])]
        after = u.split("://", 1)[1]
        cut = after.find("/") if "/" in after else after.find("?") if "?" in after else len(after)
        head, tail = u[:len(u) - len(after) + cut], after[cut:]
        for x in re.findall(r"[A-Za-z0-9][A-Za-z0-9.-]+\.[A-Za-z0-9]+", tail):
            if refs.is_ip(x) or rules.looks_like_domain(x) and not re.search(r"\.(?:php|aspx?|html?|json|jsp|cgi)$", x):
                kind = "ip" if refs.is_ip(x) else "domain"
                self.example.setdefault(kind, x.lower())
                return [(kind, head + tail.replace(x, "{q}"))]
        return []

    def declared(self, url, doc):
        """Questions described by an OpenAPI or Swagger file."""
        out = []
        base = next((s.get("url") for s in doc.get("servers") or [] if isinstance(s, dict)), None)
        base = urljoin(url, base or (doc.get("basePath") or "/")) if not doc.get("host") else "https://%s%s" % (doc["host"], doc.get("basePath") or "")
        for s in {**((doc.get("components") or {}).get("securitySchemes") or {}), **(doc.get("securityDefinitions") or {})}.values():
            if s.get("type") == "apiKey" and s.get("in") in ("header", "query"):
                self.auth = ("head", s["name"], "%s") if s["in"] == "header" else ("param", s["name"])
            elif s.get("type") in ("http", "oauth2") and s.get("scheme", "bearer") == "bearer":
                self.auth = ("head", "Authorization", "Bearer %s")
        for path, ops in (doc.get("paths") or {}).items():
            op = ops.get("get") if isinstance(ops, dict) else None
            if not isinstance(op, dict):
                continue
            ps = [p for p in [*(ops.get("parameters") or []), *(op.get("parameters") or [])] if isinstance(p, dict)]
            for kind in ("domain", "ip"):
                hit = next((p for p in ps if PARAM[kind].match(str(p.get("name"))) and p.get("in") in ("path", "query")), None)
                others = [p for p in ps if p is not hit and p.get("required") and p.get("in") in ("path", "query")]
                if hit and not others:
                    full = base.rstrip("/") + path
                    out.append((kind, full.replace("{%s}" % hit["name"], "{q}") if hit["in"] == "path" else full + "?" + hit["name"] + "={q}"))
        return sorted(out, key=lambda x: (not re.search(r"(?i)domain|dns|ip|host", x[1]), len(x[1])))

    def written(self, url, page):
        """Example addresses in documentation, and the header the examples use for the key."""
        text = html.unescape(re.sub(r"</?(?:span|b|i|em|strong|wbr|code|mark)\b[^>]*>", "", page))
        text = html.unescape(text)
        m = re.search(r"(?i)-H\s*[\"']?\s*([A-Za-z-]*(?:key|token|auth)[A-Za-z-]*)\s*:\s*(bearer |token )?", text) or re.search(r"(?i)[\"'`]((?:x-)?(?:api|auth)-?key)[\"'`]", text)
        if m and not self.auth:
            pre = (m.group(2) or "") if m.lastindex and m.lastindex > 1 else ""
            self.auth = ("head", m.group(1), pre + "%s")
        out, mine = [], rules.registrable(self.host)
        for a in re.findall(r"(?i)(?:https?://[a-z0-9.-]+|(?<![\w/]))/[^\s\"'`<>\\]*(?:<(?:domain|ip|hostname|host)>)?[^\s\"'`<>\\]*", text)[:3000]:
            a = a.rstrip(".,;)")
            full = urljoin(url, a.replace("http://", "https://")).split("#")[0]
            if rules.registrable(urlsplit(full).hostname or "") != mine or len(full) > 300:
                continue
            tail = full.split("://", 1)[1].partition("/")[2]
            m = MARK.search(tail)
            ex = next((x for x in ("example.com", "example.org", "google.com", "8.8.8.8", "1.1.1.1", "domain.com") if x in tail), None) or next((x for x in re.split(r"[/=&?]", tail) if refs.is_ip(x) or rules.looks_like_domain(x) and not re.search(r"\.(?:php|aspx?|html?|js|css|json|txt|xml|png|zip)$", x)), None)
            if m or ex:
                kind = "ip" if m and "ip" in m[0].lower() or not m and refs.is_ip(ex) else "domain"
                tail = tail[:m.start()] + "{q}" + tail[m.end():] if m else tail.replace(ex, "{q}")
                tail = re.sub(r"(?i)([?&])(?:api_?key|key|token|apikey)=[^&]*", r"\1", tail).replace("?&", "?").rstrip("?&")
                if not MARK.search(tail.replace("{q}", "")):
                    out.append((kind, full.split("://", 1)[0] + "://" + full.split("://", 1)[1].partition("/")[0] + "/" + tail))
        return sorted(dict.fromkeys(out), key=lambda x: len(x[1]))[:12]

    def forms(self, url, page):
        out = []
        for m in re.finditer(r"(?is)<form\b([^>]*)>(.*?)</form>", page):
            if re.search(r"(?i)method\s*=\s*[\"']?post", m[1]) or re.search(r"(?i)type\s*=\s*[\"']?password", m[2]):
                continue
            box = next((n for t in re.findall(r"(?is)<input\b[^>]*>", m[2]) if not re.search(r"(?i)type\s*=\s*[\"']?(?:hidden|submit|checkbox|radio|email|button)", t) for n in re.findall(r"(?i)\bname\s*=\s*[\"']?([\w.\[\]-]+)", t)), None)
            if box:
                act = html.unescape((re.search(r"(?i)action\s*=\s*[\"']([^\"']*)", m[1]) or ["", ""])[1])
                hid = [(html.unescape(n[0]), html.unescape(v[0]) if v else "") for t in re.findall(r"(?is)<input\b[^>]*hidden[^>]*>", m[2]) if (n := re.findall(r"(?i)\bname\s*=\s*[\"']([^\"']+)", t)) and (v := re.findall(r"(?i)\bvalue\s*=\s*[\"']([^\"']*)", t)) is not None]
                full = urljoin(url, act or url).split("#")[0].split("?")[0]
                if rules.registrable(urlsplit(full).hostname or "") == rules.registrable(self.host):
                    out.append((("ip" if PARAM["ip"].match(box) else "domain"), full + "?" + urlencode(hid + [(box, "QQQ")]).replace("QQQ", "{q}")))
        for l in re.findall(r"(?is)<link\b[^>]*opensearchdescription[^>]*>", page):
            m = re.search(r"(?i)href\s*=\s*[\"']([^\"']+)", l)
            x = self.get(urljoin(url, html.unescape(m[1])))[2].decode("utf-8", "replace") if m else ""
            t = re.search(r"(?i)<Url\b[^>]*type=\"(?:text/html|application/json)\"[^>]*template=\"([^\"]+)\"", x) or re.search(r"(?i)<Url\b[^>]*template=\"([^\"]+searchTerms[^\"]*)\"", x)
            if t:
                out.append(("domain", re.sub(r"\{\w+\?\}", "", html.unescape(t[1])).replace("{searchTerms}", "{q}")))
        return out

    def candidates(self):
        """(kind, address pattern, where it came from), the most reliable first."""
        given = self.pattern()
        yield from ((k, u, "the address you pasted") for k, u in given)
        root = self.get(self.base + "/")
        pages = [(self.address, self.get(self.address))] if not given and self.address.rstrip("/") != self.base else []
        pages.append((self.base + "/", root))
        late, look = [], []
        for url, (code, head, body, at) in pages:
            text = body.decode("utf-8", "replace")
            look += [urljoin(url, m) for m in re.findall(r"<([^>]+)>\s*;[^,]*rel=\"?(?:api-catalog|service-desc|service-doc)", head.get("link", ""))]
            for href, t in re.findall(r"(?is)<a\b[^>]*href\s*=\s*[\"']([^\"'#]+)[^>]*>(.*?)</a>", text):
                if DOCS.search(href) or DOCS.search(re.sub(r"<[^>]+>", "", t)):
                    look.append(urljoin(at, html.unescape(href)))
            late += [(k, u, "its search form") for k, u in self.forms(at, text)]
            yield from ((k, u, "an example on its page") for k, u in self.written(at, text))
        mine = rules.registrable(self.host)
        look = [x for x in dict.fromkeys(look) if x.startswith("https://") and rules.registrable(urlsplit(x).hostname or "") == mine][:6]
        hosts = [self.base] + (["https://api." + mine] if not self.host.startswith("api.") else [])
        spots = [self.base + s for s in SPOTS[:8]] + look + [h + s for h in hosts[1:] for s in ("/openapi.json", "/")] + [self.base + s for s in SPOTS[8:]]
        for url in dict.fromkeys(spots):
            code, head, body, at = self.get(url, wait=8)
            if code != 200:
                continue
            text = body.decode("utf-8", "replace")
            if text.lstrip()[:1] == "{":
                try:
                    doc = json.loads(text)
                except ValueError:
                    continue
                if isinstance(doc.get("paths"), dict):
                    yield from ((k, u, "its API description") for k, u in self.declared(at, doc)[:8])
                for l in (doc.get("linkset") or []) if isinstance(doc.get("linkset"), list) else []:
                    for ref in l.get("service-desc") or []:
                        r = self.get(urljoin(at, ref.get("href", "")))
                        try:
                            yield from ((k, u, "its API catalogue") for k, u in self.declared(r[3], json.loads(r[2]))[:8])
                        except (ValueError, AttributeError):
                            pass
            else:
                yield from ((k, u, "an example in its API pages") for k, u in self.written(at, text))
                m = re.search(r"(?i)[\"'(]([^\"'()\s]*(?:openapi|swagger)[^\"'()\s]*\.json)", text)
                if m:
                    try:
                        r = self.get(urljoin(at, m[1]))
                        yield from ((k, u, "its API description") for k, u in self.declared(r[3], json.loads(r[2]))[:8])
                    except (ValueError, AttributeError):
                        pass
        yield from late
        yield from ((k, self.base + p, "a usual pattern") for k, ps in USUAL.items() for p in ps)


def detect(address, key="", example=""):
    """Returns {"ok", "spec", ...}; when nothing works, what was tried and one line that helps."""
    example = str(example or "").strip().lower()
    if example and not (refs.is_ip(example) or rules.looks_like_domain(example)):
        raise ValueError("The example must be a domain name or an IP address. Solution: enter one that this website surely knows, or leave it empty.")
    s = None
    try:
        s = Search(address, key, example)
        if rules.registrable(s.host) in {rules.registrable(urlsplit(x["site"]).hostname) for x in refs.SOURCES.values() if x["site"]}:
            n = next(x["name"] for x in refs.SOURCES.values() if x["site"] and rules.registrable(urlsplit(x["site"]).hostname) == rules.registrable(s.host))
            raise Failed("%s is in the list already." % n, "Switch it on there. Enter its key if it needs one.")
        first = s.get(s.base + "/")
        if first[0] == 0 and s.last:
            raise s.last
        asks, tried = {}, set()
        for kind, url, why in s.candidates():
            if kind in asks or (kind, url) in tried or not url.startswith("https://") or len(tried) > 60:
                continue
            tried.add((kind, url))
            a = s.attempt(kind, {"url": url}, why)
            if a:
                asks[kind] = a
                other = "ip" if kind == "domain" else "domain"  # the same address often takes the other kind too
                if other not in asks:
                    for alt in dict.fromkeys([re.sub(r"(?i)domain|host(?:name)?", "ip", url) if other == "ip" else re.sub(r"(?i)\bip\b", "domain", url), url]):
                        if (other, alt) not in tried:
                            tried.add((other, alt))
                            b = s.attempt(other, {"url": alt}, why)
                            if b:
                                asks[other] = b
                                break
                if len(asks) == 2 or time.time() > s.end - BUDGET / 2:
                    break
        if asks:
            return {"ok": True, "site": s.base, "name": s.host.removeprefix("www.").removeprefix("api."), "asks": asks, "auth": s.auth if s.key else None, "tries": s.tries[-12:]}
        raise s.last if s.last and not s.tries else Failed("No way to ask this website automatically was found.", "Open the website, look up a domain there and paste the address of the result page here.")
    except Failed as e:
        err, fix = e.error, e.fix
        if s and not s.blocked and s.needs_key and "in the list" not in err:
            err = "The website refused the key." if s.key else "The website asks for a key."
            fix = "Check the key, or paste an example address from its API page as well." if s.key else "Create an account there, copy the API key and enter it above."
        elif s and s.blocked and "in the list" not in err:
            err, fix = "The website blocks automatic questions (robot check).", "Look on it for an API and paste that address with your key, or use it by hand."
        return {"ok": False, "error": err, "fix": fix, "tries": s.tries[-12:] if s else []}


def save(b, who):
    """Keep a detected website. It is detected again here, so nothing but a tested question is stored."""
    r = detect(b.get("address"), b.get("key"), b.get("example"))
    if not r["ok"]:
        raise ValueError(r["error"] + " Solution: " + r["fix"])
    from . import secrets_file, store
    title = str(b.get("name") or r["name"]).strip()[:60]
    if store.one("SELECT 1 AS x FROM ref_sources WHERE name=?", title):
        raise ValueError("A website with this name is in the list. Solution: choose another name.")
    i = "own-" + re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40] + "-" + format(int(time.time()), "x")
    w = r["auth"]
    spec = {"asks": {k: {x: a[x] for x in ("url", "noise", "body", "type") if a.get(x)} for k, a in r["asks"].items()}, "gives": "Added by %s. Asked through %s" % (who, next(iter(r["asks"].values()))["how"]), "example": {k: a["example"] for k, a in r["asks"].items()}, "gap": 3, "day": 300, "key": "needed" if w else None,
            "limit": "At most 300 questions a day; check that the terms of the website allow automatic use", **({"head": [w[1], w[2]]} if w and w[0] == "head" else {"param": w[1]} if w else {})}
    store.run("INSERT INTO ref_sources(id,name,site,enabled,spec,added,last_ok) VALUES(?,?,?,1,?,?,?)", i, title, r["site"], json.dumps(spec), store.now(), store.now())
    if w:
        secrets_file.put("ref:" + i, str(b["key"]).strip())
    store.system_log("reference_website_added", {"website": title, "address": r["site"], "asks": {k: a["url"] for k, a in spec["asks"].items()}, "by": who})
    return i
