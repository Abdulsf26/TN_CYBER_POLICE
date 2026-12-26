"""Does a page look like known phishing pages? A small trained model, run locally, that can explain itself.

The model is a list of page features and weights (app/defaults/page_model.json), learned from the public PhreshPhish
data set (CC BY 4.0). It reads only the saved page. It is one indicator, never a decision:
  likely   strong resemblance, chosen so that few genuine pages reach it
  unclear  between the two limits: a person must look
  unlikely little resemblance; other fraud (shops, investments, jobs) can still be fraud
"""
import functools
import html as H
import json
import math
import re
from urllib.parse import urljoin, urlsplit

from . import config, rules

TAG = re.compile(r"<[^>]{0,4000}>")
ATTR = re.compile(r"""([\w:-]+)\s*=\s*("[^"]*"|'[^']*'|[^\s"'>]+)""")
JS = {"decodes hidden code": r"\batob\(|unescape\(|fromCharCode", "blocks the right mouse button": r"oncontextmenu|contextmenu['\"]", "sends data to a Telegram bot": r"api\.telegram\.org/bot", "writes the page by script": r"document\.write\(", "checks for developer tools": r"devtools|debugger;",
      "sends mail or data by script": r"\$\.(?:ajax|post)\(|emailjs|formspree|formsubmit", "reads the address fragment": r"location\.hash|window\.location\.search"}


def attrs(tag):
    return {k.lower(): H.unescape(v.strip("\"'")) for k, v in ATTR.findall(tag)}


def digest(url, page):
    """The parts of a page that are compared. Plain text matching: nothing is run."""
    page = page[:1_500_000]
    base_url = (url or "").strip()
    if base_url.startswith("//"):
        base_url = "https:" + base_url
    elif not re.match(r"(?i)^[a-z][a-z0-9+.-]*:", base_url):
        base_url = "https://" + base_url.lstrip("/")
    try:
        u = urlsplit(base_url)
    except ValueError:
        u = urlsplit("https://")
    host = (u.hostname or "").lower()
    own = rules.registrable(host) if host else ""
    away = lambda x: (lambda h: h if h and rules.registrable(h) != own else "")((urlsplit(x).hostname or "").lower()) if x else ""

    def full(x):
        try:
            return urljoin(base_url, x)
        except ValueError:
            return ""
    script = " ".join(re.findall(r"(?is)<script\b[^>]*>(.*?)</script>", page))
    body = re.sub(r"(?is)<(script|style|noscript|svg|template)\b.*?</\1>|<!--.*?-->", " ", page)
    title = re.search(r"(?is)<title[^>]*>(.*?)</title>", page)
    find = lambda n: [attrs(t) for t in re.findall(r"(?is)<%s\b[^>]{0,4000}>" % n, body)]
    forms, inputs, links, imgs, frames = find("form"), find("input"), [a.get("href", "") for a in find("a")], [i.get("src", "") for i in find("img")], [i.get("src", "") for i in find("iframe")]
    srcs = [attrs(t).get("src", "") for t in re.findall(r"(?is)<script\b[^>]{0,4000}>", page)]
    metas, heads = find("meta"), find("link")

    def hosts(xs):
        out = {}
        for x in xs:
            try:
                h = away(full(x))
            except ValueError:
                h = ""
            if h:
                out[rules.registrable(h)] = out.get(rules.registrable(h), 0) + 1
        return out
    icon = next((l.get("href", "") for l in heads if "icon" in l.get("rel", "").lower()), "")
    return {"host": host, "https": u.scheme == "https", "title": " ".join(H.unescape(title[1]).split())[:200] if title else "", "text": " ".join(H.unescape(TAG.sub(" ", body)).split())[:8000],
            "inputs": [("%s %s %s" % (i.get("type", "text"), i.get("name", "") or i.get("id", ""), i.get("placeholder", ""))).lower()[:80] for i in inputs][:60], "forms": [("away" if hosts([f.get("action", "")]) else "none" if f.get("action", "") in ("", "#") else "own") + " " + f.get("method", "get").lower() for f in forms][:20],
            "links": len(links), "dead": sum(x.strip().lower() in ("", "#", "#!", "javascript:void(0)", "javascript:;", "javascript:void(0);") for x in links), "out_links": hosts(links), "out_images": hosts(imgs), "out_scripts": hosts(srcs), "images": len(imgs), "frames": len(frames), "out_icon": next(iter(hosts([icon])), ""),
            "meta": [m.get("name", m.get("property", "")).lower() for m in metas if m.get("name") or m.get("property")][:60], "generator": next((m.get("content", "")[:40].lower() for m in metas if m.get("name", "").lower() == "generator"), ""), "js": [k for k, rx in JS.items() if re.search(rx, script + page[:200000], re.I)], "script_size": len(script), "size": len(page), "canonical": next(iter(hosts([l.get("href", "") for l in heads if l.get("rel", "").lower() == "canonical"])), "")}


def bucket(n):
    return 0 if n <= 0 else min(9, 1 + int(math.log2(n)))


def features(d):
    """Named features, so that every result can be explained."""
    f = set()
    words = lambda t: [w for w in re.findall(r"[^\W\d_]{2,20}", t.lower())]
    ti, tx = words(d["title"]), words(d["text"])[:900]
    f |= {"t:" + w for w in ti} | {"w:" + w for w in tx} | {"w:%s %s" % p for p in zip(tx[:400], tx[1:400])}
    host = d["host"]
    labels = host.split(".")
    f |= {"tld:" + labels[-1], "host_labels:%d" % min(len(labels), 6), "host_len:%d" % (len(host) // 6), "host_hyphens:%d" % min(host.count("-"), 4), "host_digits:%d" % bucket(sum(c.isdigit() for c in host))}
    if re.fullmatch(r"[\d.]+", host):
        f.add("host_is_ip")
    own = rules.registrable(host)
    f.add("site:" + own if own in PLATFORMS else "site:own")
    # The path of the address is left out on purpose: genuine samples are mostly articles, phishing samples mostly start pages.
    for i in d["inputs"]:
        f.add("in_type:" + i.split(" ")[0])
        f |= {"in:" + w for w in words(i)}
    f |= {"form:" + x for x in d["forms"]} | {"js:" + x for x in d["js"]} | {"m:" + x for x in d["meta"]}
    f |= {"n_%s:%d" % (k, bucket(d[k])) for k in ("links", "images", "frames", "script_size", "size")} | {"n_text:%d" % bucket(len(d["text"])), "n_inputs:%d" % bucket(len(d["inputs"]))}
    if d["links"]:
        f.add("dead_links:%d" % (5 * d["dead"] // d["links"]))
        f.add("away_links:%d" % (5 * min(d["links"], sum(d["out_links"].values())) // d["links"]))
    if d["images"]:
        f.add("away_images:%d" % (5 * min(d["images"], sum(d["out_images"].values())) // d["images"]))
    f |= {"from:" + h for h in list(d["out_scripts"])[:30]} | {"img_from:" + h for h in list(d["out_images"])[:30]}
    if d["out_icon"]:
        f.add("icon_away")
    if d["canonical"]:
        f.add("canonical_away")
    if d["generator"]:
        f.add("gen:" + re.sub(r"[\d. ]+.*", "", d["generator"]))
    # a brand in the title that is not in the address
    if ti and not any(w in host for w in ti if len(w) > 3):
        f.add("title_not_in_address")
    if any(i.startswith("password") for i in d["inputs"]) and not d["https"]:
        f.add("password_without_https")
    return f


PLATFORMS = {"weebly.com", "wixsite.com", "webflow.io", "github.io", "pages.dev", "workers.dev", "vercel.app", "netlify.app", "web.app", "firebaseapp.com", "blogspot.com", "wordpress.com", "square.site", "godaddysites.com", "r2.dev", "glitch.me", "repl.co", "herokuapp.com", "azurewebsites.net", "windows.net", "amazonaws.com", "google.com", "sites.google.com", "framer.app", "duckdns.org", "ngrok.io", "ngrok-free.app", "myshopify.com", "typedream.app", "gitbook.io", "webcindario.com", "000webhostapp.com", "ipfs.io", "dweb.link", "cloudfront.net", "surge.sh", "render.com", "onrender.com", "strikingly.com", "jimdosite.com", "site123.me", "webador.com", "mystrikingly.com", "notion.site", "canva.site", "lovable.app", "replit.app", "vercel.com", "translate.goog", "shorturl.at"}


@functools.lru_cache(1)
def model():
    p = config.ROOT / "app" / "defaults" / "page_model.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def probability(d, m=None):
    m = m or model()
    w, got = m["weights"], [(m["weights"][x], x) for x in features(d) if x in m["weights"]]
    z = m["bias"] + sum(a for a, _ in got)
    return 1 / (1 + math.exp(-max(-30, min(30, z)))), sorted(got, reverse=True)


# ---- result for one saved page ----

SAY = {"t": 'title word "%s"', "w": 'wording "%s"', "in": 'form field "%s"', "tld": "address ends in .%s", "from": "loads code from %s", "img_from": "loads pictures from %s", "js": "script %s", "in_type": "form field of type %s", "gen": "made with %s"}
WHOLE = {"title_not_in_address": "name in the title does not occur in the address", "password_without_https": "asks for a password without encryption", "icon_away": "icon is loaded from another website", "host_is_ip": "address is a bare IP number", "canonical_away": "page names another website as its real address"}
RANGE = {"host_labels": "number of parts in the address", "host_hyphens": "hyphens in the address", "host_digits": "digits in the address", "host_len": "length of the address", "n_links": "number of links", "n_images": "number of pictures", "n_text": "amount of text", "n_size": "size of the page", "n_script_size": "amount of script", "n_inputs": "number of form fields", "n_frames": "number of frames", "dead_links": "links that lead nowhere", "away_links": "links to other websites", "away_images": "pictures from other websites", "form": "how the form sends its data"}


def say(name):
    if name in WHOLE:
        return WHOLE[name]
    k, _, v = name.partition(":")
    if k == "site" and v != "own":
        return "hosted on the free platform " + v
    return SAY[k] % v if k in SAY else RANGE.get(k)


def check(url, page):
    """{result, score, reasons} for a saved page, or None when it cannot be judged."""
    m = model()
    if not m or not page or not url:
        return None
    d = digest(url, page)
    if len(d["text"]) < 40 and not d["inputs"]:
        return None
    p, got = probability(d, m)
    why = []
    for w, name in got:
        t = say(name)
        if w > .05 and t and t not in why and not any(t in x or x in t for x in why):
            why.append(t)
        if len(why) == 6:
            break
    return {"result": "likely" if p >= m["likely"] else "unclear" if p >= m["unclear"] else "unlikely", "score": round(p, 3), "reasons": why, "model": m["version"]}
