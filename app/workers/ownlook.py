"""OWN LOOKUP: what a reference website would tell about names and addresses, found by this computer itself.

It reads public DNS and the certificate a server shows to everybody. It cannot know the past; only an archive can.
usage: python -m app.workers.ownlook domain|ip <value> <out.json>
"""
import json
import re
import socket
import ssl
import sys
from concurrent.futures import ThreadPoolExecutor

from .. import rules
from .proxy import is_public

NAMES = """www mail m app api pay payment login secure admin portal shop my account webmail cpanel ftp dev test beta blog support help verify kyc bank wallet vip trade
webdisk autodiscover cdn static assets img images media files download downloads docs status monitor vpn remote gateway gw auth sso id accounts user users member members customer clients partner
agent agents dashboard panel console manage manager system sys backend server host ns1 ns2 dns mx mx1 smtp pop imap email newsletter news info about contact forum chat live stream video game games play
casino bet sport sports card cards invest investor trading exchange coin crypto btc usdt token pg gate cash money loan loans credit recharge refund claim update otp upi netbanking online store order orders
track tracking delivery promo offer offers event web web1 www1 www2 ww1 m1 h5 wap ios android old new v1 v2 api1 api2 stage staging uat qa sandbox demo beta1 git gitlab jenkins db mysql phpmyadmin sql backup proxy s1 s2 srv1 cloud crm erp hr intranet lms""".split()


def find(name, kind="A"):
    import dns.exception
    import dns.resolver
    r = dns.resolver.Resolver()
    r.lifetime = 5
    try:
        return [x.to_text().strip('"').rstrip(".").lower() for x in r.resolve(name, kind)]
    except (dns.exception.DNSException, OSError):
        return []


def back(ip):
    """Names the owner of the address gave it, kept only when the name leads back to the same address."""
    import dns.reversename
    return [n for n in find(dns.reversename.from_address(ip), "PTR") if rules.looks_like_domain(n) and ip in find(n, "AAAA" if ":" in ip else "A")]


def shown(ip, host=None):
    """The certificate of the server: with a name, or the one it shows to a visitor who gives no name."""
    from cryptography import x509
    c = ssl.create_default_context()
    c.check_hostname, c.verify_mode = False, ssl.CERT_NONE
    try:
        with c.wrap_socket(socket.create_connection((ip, 443), 6), server_hostname=host) as s:
            x = x509.load_der_x509_certificate(s.getpeercert(True))
        names = x.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)
    except (OSError, ValueError, x509.ExtensionNotFound):
        return None
    issuer = next((a.value for a in x.issuer if a.oid.dotted_string == "2.5.4.10"), x.issuer.rfc4514_string())
    names = sorted({n.lower().removeprefix("*.") for n in names if rules.looks_like_domain(n.lower().removeprefix("*."))})
    return {"k": "cert", "names": names[:100], "issuer": issuer, "first": x.not_valid_before_utc.date().isoformat(), "last": x.not_valid_after_utc.date().isoformat(), "id": "%x" % x.serial_number,
            **({"many": True} if len({rules.registrable(n) for n in names}) > 20 else {})}


def lookup(kind, v):
    out = []
    if kind == "ip":
        out += [{"k": "ip", "d": n, "ip": v} for n in back(v)]
        c = shown(v)
        if c and not c.get("many"):
            with ThreadPoolExecutor(8) as ex:
                for n, ips in zip(c["names"][:20], ex.map(find, c["names"][:20])):
                    if v in ips:
                        out.append({"k": "ip", "d": n, "ip": v})
        return out
    ips = [i for i in find(v) if re.fullmatch(r"[\d.]+", i) and is_public(i)]
    out += [{"k": "ip", "d": v, "ip": i} for i in ips[:10]]
    out += [{"k": "nsh", "d": v, "ns": n} for n in find(v, "NS")[:8]]
    c = ips and shown(ips[0], v)
    if c:
        out.append(c)
    wild = set(find("no-such-name-4711." + v))  # an answer to any name proves nothing
    with ThreadPoolExecutor(8) as ex:
        for n, got in zip(NAMES, ex.map(lambda n: find(n + "." + v), NAMES)):
            got = [i for i in got if re.fullmatch(r"[\d.]+", i) and is_public(i) and i not in wild]
            out += [{"k": "ip", "d": n + "." + v, "ip": i} for i in got[:3]]
    return out


if __name__ == "__main__":
    try:
        res = {"ok": True, "found": lookup(sys.argv[1], sys.argv[2])}
    except Exception as e:
        res = {"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:300])}
    with open(sys.argv[-1], "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)
