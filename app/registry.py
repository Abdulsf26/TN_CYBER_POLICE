"""Our own registration lookup. It asks the registry of the ending directly; no lookup website is in between.

Order: 1. RDAP server of the registry, from the list kept in defaults/rdap.json (IANA's public table)
       2. WHOIS of the registry, port 43, found through whois.iana.org
       3. rdap.org, only when both failed
Standard library only.
"""
import json
import re
import socket
import urllib.error
import urllib.request
from pathlib import Path

TABLE = json.loads((Path(__file__).parent / "defaults" / "rdap.json").read_text(encoding="utf-8"))
AGENT = {"Accept": "application/rdap+json", "User-Agent": "patrol-domain-lookup"}


def rdap_url(domain):
    base = TABLE["tld"].get(domain.rsplit(".", 1)[-1].lower())
    return base and base.rstrip("/") + "/domain/" + domain


def ip_url(ip):
    base = TABLE["ip4"].get(ip.split(".")[0]) if ":" not in ip else None
    return base and base.rstrip("/") + "/ip/" + ip


def _get(url, opener=None, timeout=15):
    with (opener.open if opener else urllib.request.urlopen)(urllib.request.Request(url, headers=AGENT), timeout=timeout) as r:
        return json.loads(r.read(2_000_000))


def rdap(own, last, opener=None, timeout=15):
    """(answer, who answered). A clear 404 of the registry itself counts as an answer and is raised."""
    err = None
    for url in (own, last):
        if not url:
            continue
        try:
            return _get(url, opener, timeout), "registry" if url == own else "rdap.org"
        except urllib.error.HTTPError as e:
            if e.code == 404 and url == own:
                raise
            err = e
        except Exception as e:
            err = e
    raise err


def ask(server, line, timeout=10):
    """One WHOIS question. The server must be a public address."""
    from .workers.proxy import is_public
    ip = next((a[4][0] for a in socket.getaddrinfo(server, 43, type=socket.SOCK_STREAM) if is_public(a[4][0])), None)
    if not ip:
        raise OSError("no public address for " + server)
    out = b""
    with socket.create_connection((ip, 43), timeout) as s:
        s.settimeout(timeout)
        s.sendall(line.encode("ascii", "ignore") + b"\r\n")
        while len(out) < 200_000:
            b = s.recv(8192)
            if not b:
                break
            out += b
    return out.decode("utf-8", "replace")


def whois_server(tld):
    m = re.search(r"(?im)^(?:whois|refer):\s*([a-z0-9.-]+)", ask("whois.iana.org", tld))
    return m and m[1]


def read(text):
    """The common fields of a WHOIS answer, in the same form as the RDAP reader gives."""
    def f(*names):
        for n in names:
            m = re.search(r"(?im)^\s*(?:%s)\s*:\s*(\S.*?)\s*$" % n, text)
            if m:
                return m[1]
    def day(v):
        m = re.match(r"(\d{4}-\d\d-\d\d)(T\d\d:\d\d:\d\d)?", (v or "").replace("/", "-").replace(".", "-") if v and not re.match(r"\d{4}-\d\d-\d\dT", v) else v or "")
        return m and m[1] + (m[2] or "T00:00:00")
    owner = f("registrant organi[sz]ation", "registrant name", "registrant", "org-name")
    hidden = not owner or bool(re.search(r"(?i)privacy|redacted|proxy|whoisguard|withheld|not disclosed|data protected", owner))
    mail = f("registrant email")
    return {"registrar": f("registrar", "registrar name", "sponsoring registrar"), "created": day(f("creation date", "created(?: on)?", "registered(?: on)?", "domain registration date")), "expires": day(f("registry expiry date", "registrar registration expiration date", "expiry date", "expiration date", "expires(?: on)?", "paid-till")),
            "changed": day(f("updated date", "last updated(?: on)?", "changed")), "status": [s.split()[0] for s in re.findall(r"(?im)^\s*(?:domain )?status\s*:\s*(\S.*)$", text)][:10],
            "nameservers": sorted({n.lower().rstrip(".") for n in re.findall(r"(?im)^\s*(?:name server|nserver|nameserver)s?\s*:\s*([a-z0-9.-]+\.[a-z0-9-]+)", text)}), "abuse_email": f("registrar abuse contact email"),
            "registrant": [owner] if owner else [], "contact_email": mail if mail and "@" in mail and " " not in mail else None, "registrant_hidden": hidden}


def whois(domain):
    """None when the registry does not know the domain."""
    server = whois_server(domain.rsplit(".", 1)[-1])
    if not server:
        raise OSError("this ending has no WHOIS service")
    text = ask(server, "domain " + domain if server == "whois.verisign-grs.com" else domain)
    if re.search(r"(?im)^\s*(?:no match|not found|no data found|no entries found|domain not found|the queried object does not exist|.{0,60}is available)", text[:1500]):
        return None
    out = read(text)
    if not (out["created"] or out["registrar"] or out["nameservers"]):
        raise OSError("the WHOIS answer could not be read")
    return out
