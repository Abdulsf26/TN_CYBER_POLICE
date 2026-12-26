"""An older public copy of a page that cannot be opened any more, from the Internet Archive (Wayback Machine) or, when that has
nothing or does not answer, from Arquivo.pt, the public web archive of Portugal.

Only the address without its parameters is sent, because parameters can name a victim. Such a copy shows what the archive saw on that
day. It is stored next to the capture, never in place of it, and it does not count for the risk score.
"""
import http.client
import json
import threading
import time
from urllib.parse import quote, urlsplit

from . import config, net, rules

HOST = "web.archive.org"
DEMO = "archive-demo.test"  # the practice archive of `run.py --demo`; real names never go there and .test names never leave the computer
GAP = 2
_lock, _last = threading.Lock(), [0.0]


def bare(url):
    """Host and path only."""
    u = urlsplit(url)
    return (u.hostname or "").lower() + (u.path or "/")


def allowed(host):
    return rules.looks_like_domain(host) and not host.rsplit(".", 1)[-1] in ("test", "invalid", "example", "local", "localhost", "onion", "internal")


def _ask(path, demo):
    with _lock:  # one question every two seconds: the archive is free and asks for restraint
        wait = _last[0] + GAP - time.time()
        if wait > 0 and not demo:
            time.sleep(wait)
        try:
            if demo:
                c = http.client.HTTPConnection(*demo, timeout=10)
                c.request("GET", path, headers={"Host": DEMO})
                r = c.getresponse()
                return r.status, r.read(500_000)
            for n in range(2):
                st, _, body, _ = net.fetch("https://%s%s" % (HOST, path), timeout=40)
                if st not in (429, 502, 503, 504) or n:
                    return st, body
                time.sleep(15)
        finally:
            _last[0] = time.time()


def second(url):
    """The same question to Arquivo.pt."""
    host = (urlsplit(url).hostname or "").lower()
    for what in dict.fromkeys([bare(url), host + "/"]):
        st, _, body, _ = net.fetch("https://arquivo.pt/wayback/cdx?url=%s&output=json&limit=400" % quote(what, safe=""), timeout=30)
        if st != 200:
            return []
        rows = [json.loads(x) for x in (body or b"").splitlines() if x.strip()]
        rows = [r for r in rows if r.get("status") == "200" and r.get("mime") == "text/html" and str(r.get("timestamp")).isdigit() and len(r["timestamp"]) == 14]
        if rows:
            return [{"time": "%s-%s-%s %s:%s UTC" % (t[:4], t[4:6], t[6:8], t[8:10], t[10:12]), "stamp": t, "original": r["url"], "front": what != bare(url), "open": "https://arquivo.pt/noFrame/replay/%smp_/%s" % (t, r["url"])} for r in rows[:-9:-1] for t in [r["timestamp"]]]
    return []


def find(url):
    """The Internet Archive first, Arquivo.pt when it gives nothing."""
    try:
        found, note = _first(url)
    except Exception as e:
        found, note = [], "The Internet Archive did not answer: %s" % str(e)[:150]
    if not found and allowed((urlsplit(url).hostname or "").lower()):
        try:
            found = second(url)
        except Exception:
            pass
        note = "" if found else note + ". Arquivo.pt has none either"
    return found, note


def _first(url):
    """The newest usable copies, newest first: ([{time, original, open}], note). Falls back to the front page of the website."""
    host = (urlsplit(url).hostname or "").lower()
    demo = config.demo_hosts().get(DEMO) if host.endswith(".test") else None
    if not demo and not allowed(host):
        return [], "No public archive for this address"
    tries = [bare(url)] + ([host + "/"] if urlsplit(url).path not in ("", "/") else [])
    for what in tries:
        st, body = _ask("/cdx/search/cdx?url=%s&output=json&fl=timestamp,original,digest&filter=statuscode:200&filter=mimetype:text/html&collapse=digest&limit=-8" % quote(what, safe=""), demo)
        if st != 200:
            return [], "The archive answered HTTP %d" % st
        try:
            rows = json.loads(body or b"[]")[1:]
        except ValueError:
            return [], "The answer of the archive could not be read"
        if rows:
            base = "http://" + DEMO if demo else "https://" + HOST
            return [{"time": "%s-%s-%s %s:%s UTC" % (t[:4], t[4:6], t[6:8], t[8:10], t[10:12]), "stamp": t, "original": o, "front": what != tries[0], "open": "%s/web/%sif_/%s" % (base, t, o)} for t, o, _ in reversed(rows) if len(t) == 14 and t.isdigit()], ""
    return [], "The archive has no copy"
