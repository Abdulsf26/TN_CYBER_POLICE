"""Domain intelligence from public registries only: RDAP, DNS, IP/ASN ownership and the TLS certificate. Passive, read-only.

usage: python -m app.workers.domain <host> [dns,hosting,registrar,ssl] <out.json>
"""
import hashlib
import json
import re
import socket
import ssl
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

from .. import registry, rules
from .proxy import is_public


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def people(ents, roles):
    """Names and e-mail addresses of the RDAP contacts with one of the roles, nested contacts included."""
    names, mails = [], []
    for e in ents or []:
        hit = set(e.get("roles", [])) & roles
        for x in (e.get("vcardArray") or [0, []])[1] if hit else ():
            v = x[3] if len(x) > 3 and isinstance(x[3], str) else ""
            if x[0] == "fn" and v or x[0] == "org" and v:
                names.append(v)
            elif x[0] == "email" and v:
                mails.append(v)
        n, m = people(e.get("entities"), roles)
        names, mails = names + n, mails + m
    return list(dict.fromkeys(names)), list(dict.fromkeys(mails))


def registration(dom):
    try:
        d, by = registry.rdap(registry.rdap_url(dom), None)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {"error": "not registered"}
        d = None
    except Exception:
        d = None
    if d is None:  # no RDAP for this ending, or it did not answer: WHOIS, then the public redirector
        try:
            w = registry.whois(dom)
            return {**w, "asked": "registry, WHOIS"} if w else {"error": "not registered"}
        except Exception as e:
            why = str(e)[:200]
        try:
            d, by = registry.rdap(None, "https://rdap.org/domain/" + dom)
        except urllib.error.HTTPError as e:
            return {"error": "not registered, or this ending has no public registration service" if e.code == 404 else "registry answered HTTP %d" % e.code}
        except Exception as e:
            return {"error": "%s; %s" % (why, str(e)[:150])}
    ev = {e.get("eventAction"): (e.get("eventDate") or "")[:19] for e in d.get("events", [])}
    registrar, _ = people(d.get("entities"), {"registrar"})
    _, abuse = people(d.get("entities"), {"abuse"})
    owner, owner_mail = people(d.get("entities"), {"registrant"})
    hidden = not owner or bool(re.search(r"(?i)privacy|redacted|proxy|whoisguard|withheld|not disclosed|data protected", " ".join(owner)))
    return {"asked": "registry, RDAP" if by == "registry" else by, "registrar": registrar[0] if registrar else None, "created": ev.get("registration"), "expires": ev.get("expiration"), "changed": ev.get("last changed"), "status": d.get("status", []),
            "nameservers": sorted((n.get("ldhName") or "").lower() for n in d.get("nameservers", [])), "abuse_email": abuse[0] if abuse else None, "registrant": owner, "contact_email": owner_mail[0] if owner_mail else None, "registrant_hidden": hidden}


def dns_records(host, dom):
    import dns.exception
    import dns.resolver
    r, out, errors = dns.resolver.Resolver(), {}, []
    r.lifetime = 8
    try:  # a name service of the provider that is down or blocks: ask the public ones
        r.resolve(dom, "SOA", raise_on_no_answer=False)
    except (dns.exception.DNSException, OSError):
        pub = dns.resolver.Resolver(configure=False)
        pub.nameservers, pub.lifetime = ["1.1.1.1", "8.8.8.8", "9.9.9.9"], 8
        try:
            pub.resolve(dom, "SOA", raise_on_no_answer=False)
            r = pub
            errors.append("answered by a public name service only")
        except (dns.exception.DNSException, OSError):
            pass
    for name, t in ((host, "A"), (host, "AAAA"), (host, "CNAME"), (dom, "NS"), (dom, "MX"), (dom, "TXT"), (dom, "SOA")):
        try:
            out[t] = sorted(x.to_text().strip('"').rstrip(".").lower() if t not in ("TXT",) else x.to_text()[:300] for x in r.resolve(name, t, raise_on_no_answer=False))[:20]
        except dns.resolver.NXDOMAIN:
            out[t] = []
            errors.append("name does not exist")
        except (dns.exception.DNSException, OSError) as e:
            out[t] = []
            errors.append("%s: %s" % (t, type(e).__name__))
    return out, sorted(set(errors))


def owner_of(ip):
    out = {"ip": ip}
    try:
        import dns.resolver
        r = dns.resolver.Resolver()
        r.lifetime = 8
        if ":" not in ip:
            q = r.resolve(".".join(reversed(ip.split("."))) + ".origin.asn.cymru.com", "TXT")
            asn, prefix, country, *_ = [x.strip() for x in next(iter(q)).to_text().strip('"').split("|")]
            out.update(asn="AS" + asn.split()[0], prefix=prefix, country=country)
            name = next(iter(r.resolve("AS%s.asn.cymru.com" % asn.split()[0], "TXT"))).to_text().strip('"').split("|")[-1].strip()
            out["as_name"] = name
    except Exception as e:
        out["asn_error"] = type(e).__name__
    try:
        d, _ = registry.rdap(registry.ip_url(ip), "https://rdap.org/ip/" + ip)
        names, _ = people(d.get("entities"), {"registrant"})
        _, abuse = people(d.get("entities"), {"abuse"})
        out.update(network=d.get("name"), organisation=names[0] if names else out.get("as_name") or d.get("name"), abuse_email=abuse[0] if abuse else None, country=out.get("country") or d.get("country"))
    except Exception as e:
        out["rdap_error"] = str(e)[:120]
    if not out.get("organisation") or not out.get("asn"):  # neither answered: one more free register
        try:
            with urllib.request.urlopen(urllib.request.Request("https://ipwho.is/" + ip, headers={"User-Agent": "cyber-patrol"}), timeout=12) as a:
                d = json.loads(a.read(200_000))
            c = d.get("connection") or {}
            if d.get("success"):
                out.update({k: v for k, v in {"asn": "AS%s" % c["asn"] if c.get("asn") else None, "as_name": c.get("isp"), "organisation": c.get("org") or c.get("isp"), "country": d.get("country_code"), "asked": "ipwho.is"}.items() if v and not out.get(k)})
        except Exception:
            pass
    return out


def certificate(host, ip):
    from cryptography import x509
    from cryptography.x509.oid import NameOID
    out = {}
    try:
        with ssl.create_default_context().wrap_socket(socket.create_connection((ip, 443), 10), server_hostname=host) as s:
            out.update(trusted=True, protocol=s.version())
            der = s.getpeercert(True)
    except ssl.SSLError as e:
        out.update(trusted=False, problem=getattr(e, "verify_message", "") or str(e)[:150])
        c = ssl.create_default_context()
        c.check_hostname, c.verify_mode = False, ssl.CERT_NONE
        try:
            with c.wrap_socket(socket.create_connection((ip, 443), 10), server_hostname=host) as s:
                out["protocol"], der = s.version(), s.getpeercert(True)
        except (OSError, ssl.SSLError) as e2:
            return {**out, "error": str(e2)[:150]}
    except OSError as e:
        return {"error": "no HTTPS service: %s" % e}
    x = x509.load_der_x509_certificate(der)
    name = lambda n: next((a.value for o in (NameOID.ORGANIZATION_NAME, NameOID.COMMON_NAME) for a in n.get_attributes_for_oid(o)), n.rfc4514_string())
    try:
        san = x.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)[:100]
    except x509.ExtensionNotFound:
        san = []
    return {**out, "subject": x.subject.rfc4514_string(), "issuer": name(x.issuer), "valid_from": x.not_valid_before_utc.isoformat()[:19], "valid_to": x.not_valid_after_utc.isoformat()[:19],
            "names": san, "sha256": hashlib.sha256(der).hexdigest(), "self_signed": x.issuer == x.subject}


def lookup(host, parts=("dns", "hosting", "registrar", "ssl")):
    dom = rules.registrable(host)
    out = {"host": host, "domain": dom, "time": now(), "practice": False, "registration": registration(dom) if "registrar" in parts else {}}
    out["dns"], out["dns_errors"] = dns_records(host, dom)
    try:
        import dns.resolver
        out["ttl"] = dns.resolver.resolve(host, "A", lifetime=5).rrset.ttl
    except Exception:
        out["ttl"] = None  # not needed for anything but the check for rotating addresses
    ips = [i for i in out["dns"].get("A", []) + out["dns"].get("AAAA", []) if re.fullmatch(r"[0-9a-f.:]+", i)]
    if not ips:
        try:
            ips = sorted({i[4][0] for i in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)})
        except (socket.gaierror, UnicodeError):
            pass
    out["ips"] = [owner_of(i) if "hosting" in parts else {"ip": i} for i in ips[:3 if "hosting" in parts else 20] if is_public(i)]
    out["private_address"] = [i for i in ips if not is_public(i)]
    v4 = next((i["ip"] for i in out["ips"] if ":" not in i["ip"]), None) or next((i["ip"] for i in out["ips"]), None)
    out["tls"] = {} if "ssl" not in parts else certificate(host, v4) if v4 else {"error": "the name has no public address"}
    return out


if __name__ == "__main__":
    try:
        res = {"ok": True, "info": lookup(sys.argv[1], *([tuple(sys.argv[2].split(","))] if len(sys.argv) > 3 else []))}
    except Exception as e:
        res = {"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:300])}
    with open(sys.argv[-1], "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)
