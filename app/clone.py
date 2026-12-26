"""The saved website as a folder: HTML, CSS, pictures and fonts in the order the website itself has them.

It is made from the files of a capture each time it is asked for, so the evidence stays as it was taken. Addresses inside
the pages are turned into places inside the folder, so index.html opens without internet. Nothing in it can run: scripts
are kept as text files, forms lead nowhere, and every page carries a rule that forbids the browser to load from outside.
"""
import hashlib
import html
import json
import posixpath
import re
import zipfile
from urllib.parse import quote, unquote, urljoin, urlsplit

from . import store

GUARD = "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'self' file: data: blob: 'unsafe-inline'; script-src 'none'; object-src 'none'; frame-src 'self' file:; form-action 'none'; base-uri 'none'\">"
ENDS = {"text/css": ".css", "text/html": ".html", "image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp", "image/svg+xml": ".svg", "image/x-icon": ".ico", "image/vnd.microsoft.icon": ".ico", "image/avif": ".avif",
        "font/woff2": ".woff2", "font/woff": ".woff", "application/json": ".json", "text/plain": ".txt"}
RISKY = re.compile(r"(?i)\.(?:js|mjs|jse|vbs|wsf|hta|exe|bat|cmd|ps1|scr|msi|lnk|jar|php\d?|aspx?|jsp|cgi|url|html?\.saved)$")
DEVICE = re.compile(r"(?i)^(?:con|prn|aux|nul|com\d|lpt\d)(?:\.|$)")
KIND = {".html": "page", ".css": "style", ".json": "data", ".woff": "font", ".woff2": "font", ".ttf": "font", ".otf": "font"}


def part(s):
    """One piece of an address as a file name that Windows accepts too."""
    s = re.sub(r'[\x00-\x1f<>:"/\\|?*%]', "_", unquote(s)).strip(". ")
    if len(s) > 70:
        s = s[:40] + "_" + hashlib.sha256(s.encode()).hexdigest()[:8] + s[-20:].lstrip(". ")
    return "_" + s if DEVICE.match(s) else s or "_"


def place(url, mime, page):
    u = urlsplit(url)
    mime = (mime or "").split(";")[0].strip().lower()
    bits = [part(x) for x in u.path.split("/") if x]
    if not bits or u.path.endswith("/"):
        bits.append("index")
    name, ext = posixpath.splitext(bits[-1])
    if u.query:
        name += "_" + hashlib.sha256(u.query.encode()).hexdigest()[:6]
    want = ".html" if page or mime == "text/html" else ".js.txt" if "javascript" in mime or ext.lower() in (".js", ".mjs") else ENDS.get(mime)
    if want and ext.lower() != want and not (want == ".jpg" and ext.lower() == ".jpeg"):
        ext = want if want == ".js.txt" or not ext or page or mime in ENDS else ext
    if RISKY.search(name + ext):
        ext += ".txt"
    return "/".join([part(u.hostname or "local"), *bits[:-1][:8], name + ext])


def load(d):
    """The saved copy: {address: (file, type)} and the pages. Captures made before the copy existed are shown from their page source."""
    p = d / "clone.json"
    if p.exists():
        c = json.loads(p.read_text(encoding="utf-8"))
    else:
        rec = json.loads((d / "capture.json").read_text(encoding="utf-8"))
        res = json.loads((d / "requests.json").read_text(encoding="utf-8"))["responses"]
        c = {"pages": [{"label": "Main page", "view": "computer", "url": (rec["final_url"] or "").split("#")[0], "file": "page.html.txt", "title": rec["title"]}] if (d / "page.html.txt").exists() else [],
             "files": {r["url"].split("#")[0]: {"file": r["file"], "mime": r["mime"]} for r in res if r["file"]}, "redirects": {}}
    return c


class Copy:
    def __init__(self, folder):
        self.d = folder
        self.rec = json.loads((folder / "capture.json").read_text(encoding="utf-8"))
        self.c = load(folder)
        self.at, self.files, used, self.pages = {}, {}, set(), []
        for p in self.c["pages"]:
            t = "_phone/index.html" if p.get("view") == "phone" else place(p["url"], "", True)
            t = self._free(t, used)
            if p.get("view") != "phone":
                self.at.setdefault(p["url"], t)
            self.files[t] = {"src": p["file"], "url": p["url"], "kind": "page"}
            self.pages.append({**p, "path": t})
        for url, f in self.c["files"].items():
            if not url.startswith("http") or url in self.at:
                continue
            t = self._free(place(url, f.get("mime"), False), used)
            self.at[url] = t
            ext = posixpath.splitext(t)[1].lower()
            self.files[t] = {"src": f["file"], "url": url, "kind": "script" if t.endswith(".js.txt") else KIND.get(ext) or ("picture" if (f.get("mime") or "").startswith("image/") else "file")}
        shots = {x.get("file"): x.get("shot") for x in self.rec.get("linked_pages", [])}
        for p in self.pages:
            s = "screenshot.png" if p["label"] == "Main page" else "pages/phone.png" if p.get("view") == "phone" else shots.get(p["file"])
            if s and (folder / s).is_file():
                p["shot"] = "_screenshots/%s.png" % re.sub(r"\W+", "_", p["path"].removesuffix(".html"))[-80:].strip("_")
                p["picture"] = s  # the name inside the capture
                self.files[p["shot"]] = {"src": s, "url": p["url"], "kind": "screenshot"}

    @staticmethod
    def _free(t, used):
        """A name that differs only in capitals is the same file on Windows. A file and a folder cannot share a name either."""
        stem, ext, n = *posixpath.splitext(t), 1
        while t.lower() in used:
            n += 1
            t = "%s_%d%s" % (stem, n, ext)
        used.add(t.lower())
        return t

    def find(self, base, link):
        """(place in the folder, fragment) of a link, or None when it was not saved."""
        try:
            full = urljoin(base, html.unescape(link).strip())
        except ValueError:
            return None
        url, _, frag = full.partition("#")
        for _ in range(8):
            for u in (url, url.rstrip("/"), url + "/"):
                if u in self.at:
                    return self.at[u], frag
            if url not in self.c.get("redirects", {}):
                return None
            url = self.c["redirects"][url]
        return None

    def rel(self, here, there, frag=""):
        return quote(posixpath.relpath(there, posixpath.dirname(here) or "."), safe="/._-~()") + ("#" + quote(frag, safe="") if frag else "")

    def css(self, text, base, here):
        def one(m):
            link = (m[2] or "").strip()
            if link.startswith(("data:", "#")) or not link:
                return m[0]
            hit = self.find(base, link)
            return "url(%s)" % (json.dumps(self.rel(here, hit[0])) if hit else '"data:,"')

        def imp(m):
            hit = self.find(base, m[2])
            return "@import %s" % json.dumps(self.rel(here, hit[0])) if hit else "/* not saved */@import \"data:text/css,\""
        text = re.sub(r"""@import\s+(["'])(.*?)\1""", imp, text)
        return re.sub(r"""url\(\s*(["']?)(.*?)\1\s*\)""", one, text)

    def page(self, text, base, here):
        m = re.search(r"""(?i)<base[^>]+href=["']([^"']+)""", text)
        if m:
            base = urljoin(base, html.unescape(m[1]))
        text = re.sub(r"(?is)<script\b.*?</script\s*>|<script\b[^>]*>|<base\b[^>]*>|<meta[^>]+http-equiv=[\"']?refresh[^>]*>|<link\b[^>]*\b(?:preconnect|dns-prefetch|prefetch|prerender|modulepreload)\b[^>]*>", "", text)

        def tag(m):
            t, name = m[0], m[1].lower()

            def attr(a):
                key, link = a[1].lower(), a[3] if a[2] else a[4]
                if key in ("srcset", "integrity", "crossorigin", "ping") or key.startswith("on"):
                    return ""
                if key == "target":  # a saved page opens in its own place, not in a new window
                    return "" if name in ("a", "area", "form") else a[0]
                if key == "style":
                    return ' style="%s"' % html.escape(self.css(html.unescape(link), base, here), True)
                if key == "action" or key == "formaction":
                    return ' data-sent-to="%s"' % html.escape(html.unescape(link), True)
                if html.unescape(link).strip().startswith(("#", "data:image", "data:font")):
                    return a[0]
                hit = self.find(base, link)
                if hit:
                    return ' %s="%s"' % (key, html.escape(self.rel(here, *hit), True))
                if name in ("a", "area"):
                    return ' href="#" title="NOT SAVED: %s"' % html.escape(html.unescape(link)[:300], True)
                return ' data-not-saved="%s"' % html.escape(html.unescape(link)[:300], True)
            return re.sub(r"""(?is)\s(href|src|poster|data|action|formaction|style|srcset|integrity|crossorigin|ping|target|on\w+)\s*=\s*(?:(["'])(.*?)\2|([^\s"'>]+))""", attr, t)
        text = re.sub(r"""(?s)<([a-zA-Z][\w:-]*)(?:\s(?:[^<>"']|"[^"]*"|'[^']*')*)?>""", tag, text)
        text = re.sub(r"(?is)(<style\b[^>]*>)(.*?)(</style>)", lambda m: m[1] + self.css(m[2], base, here) + m[3], text)
        head = re.search(r"(?i)<head\b[^>]*>", text)
        return text[:head.end()] + GUARD + text[head.end():] if head else GUARD + text

    def read(self, t):
        """The content of one file of the folder, already made harmless."""
        f = self.files[t]
        b = (self.d / f["src"]).read_bytes()
        if t.endswith(".html"):
            m = re.search(rb"""(?i)<meta[^>]+charset=["']?([\w-]+)""", b[:3000]) if not f["src"].startswith("clone/") else None
            try:
                s = b.decode(m[1].decode() if m else "utf-8", "replace")
            except LookupError:
                s = b.decode("utf-8", "replace")
            if not re.search(r"(?i)<meta[^>]+charset", s[:3000]):
                s = '<meta charset="utf-8">' + s
            return re.sub(r"""(?i)(<meta[^>]+charset=["']?)[\w-]+""", r"\1utf-8", self.page(s, f["url"], t), count=1).encode()
        if t.endswith(".css"):
            return self.css(b.decode("utf-8", "replace"), f["url"], t).encode()
        if t.endswith(".svg"):  # opened alone, a picture of this kind could run a script
            s = re.sub(r"(?is)<script\b.*?</script\s*>|<script\b[^>]*/>|<foreignObject\b.*?</foreignObject\s*>", "", b.decode("utf-8", "replace"))
            return re.sub(r"""(?is)\son\w+\s*=\s*(["']).*?\1|(?:xlink:)?href\s*=\s*(["'])\s*javascript:.*?\2""", "", s).encode()
        return b

    def tree(self):
        out = [{"path": t, "size": (self.d / f["src"]).stat().st_size, "url": f["url"], "kind": f["kind"]} for t, f in self.files.items() if (self.d / f["src"]).is_file()]
        return {"files": sorted(out, key=lambda x: x["path"].lower()), "pages": [{k: p.get(k) for k in ("label", "title", "url", "path", "shot", "picture", "view")} for p in self.pages], "left": self.rec.get("linked_left", 0), "links": self.unopened()}

    def unopened(self):
        """The addresses that were seen on the saved pages but not opened, each with the page it stands on."""
        seen = {}
        for x in self.rec.get("link_trail") or []:
            seen.setdefault(x["to"].split("#")[0], x)
        return [{"url": u, "from": seen.get(u.split("#")[0], {}).get("from", ""), "text": seen.get(u.split("#")[0], {}).get("text", "")} for u in self.rec.get("not_opened") or []]

    def cover(self):
        """index.html of the folder: every saved page with its picture."""
        e, r = lambda x: html.escape(str(x or ""), True), self.rec
        cards = "".join('<li><a href="%s">%s<b>%s</b><span>%s</span></a></li>' % (quote(p["path"]), '<img src="%s" alt="">' % quote(p["shot"]) if p.get("shot") else "<i></i>", e(p["title"] or p["label"]), e(p["url"])) for p in self.pages)
        return ("<!doctype html><html lang=\"en\"><meta charset=\"utf-8\">" + GUARD + "<meta name=\"viewport\" content=\"width=device-width\"><title>SAVED WEBSITE</title><style>body{font:16px/1.5 system-ui,sans-serif;margin:0 auto;max-width:1200px;padding:32px 20px;color:#000}h1{color:#790b13;margin:0 0 4px;overflow-wrap:anywhere}"
                "ul{list-style:none;padding:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:20px}a{display:block;border:1px solid #cfc6bf;border-radius:4px;overflow:hidden;color:#000;text-decoration:none}a:hover{border-color:#790b13}img,i{display:block;width:100%;height:180px;object-fit:cover;object-position:top;background:#f6f1ec}"
                "b,span{display:block;padding:0 12px;overflow-wrap:anywhere}b{padding-top:10px}span{padding-bottom:12px;font-size:14px}p{background:#fff0dc;padding:12px 16px;border-radius:4px}</style><h1>" + e(r.get("title") or r.get("requested_url")) + "</h1><div>" + e(r.get("final_url") or r.get("requested_url")) + "<br>SAVED " + e(str(r.get("accessed_utc"))[:19].replace("T", " ")) + " UTC</div>"
                "<p>Saved copy for reading. Scripts and forms do not work and nothing is loaded from the internet. The evidence is the capture itself with its hash list, not this copy.</p><ul>" + cards + "</ul></html>").encode()

    def items(self):
        yield "index.html", self.cover()
        for t, f in self.files.items():
            if (self.d / f["src"]).is_file():
                yield t, self.read(t)


def write_zip(folder, out):
    c = Copy(folder)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for name, data in c.items():
            z.writestr(name, data)
    return out


def folder_name(j):
    return "WEBSITE_%s_%s" % (store.safe_name(urlsplit(j["url"]).hostname or "site"), j["id"])
