"""HOSTS AND PORTS of one website: which host names still answer, and which services its server offers.

Host names are looked up in public DNS. Ports are asked with an ordinary connection, by Nmap when it is installed and otherwise by this
program. Nothing is sent that tries a password or a weakness.
usage: python -m app.workers.ports <out.json>   (stdin: {"hosts": [...], "ips": [...], "nmap": "path or empty"})
"""
import json
import re
import socket
import ssl
import subprocess
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

from .ownlook import find
from .proxy import is_public

USUAL = {21: "FTP", 22: "SSH", 23: "Telnet", 25: "SMTP", 53: "DNS", 80: "HTTP", 81: "HTTP", 110: "POP3", 111: "RPC", 135: "Windows RPC", 139: "NetBIOS", 143: "IMAP", 389: "LDAP", 443: "HTTPS", 445: "Windows file sharing", 465: "SMTPS", 587: "SMTP", 591: "HTTP", 631: "Printing",
         873: "rsync", 888: "HTTP", 902: "VMware", 989: "FTPS", 990: "FTPS", 993: "IMAPS", 995: "POP3S", 1080: "SOCKS proxy", 1194: "OpenVPN", 1433: "SQL Server", 1521: "Oracle", 1723: "PPTP", 1883: "MQTT", 2049: "NFS", 2082: "cPanel", 2083: "cPanel", 2086: "WHM", 2087: "WHM", 2095: "Webmail",
         2096: "Webmail", 2181: "ZooKeeper", 2222: "SSH", 2375: "Docker", 3000: "Web application", 3128: "Proxy", 3306: "MySQL", 3389: "Remote desktop", 4443: "HTTPS", 5000: "Web application", 5001: "Web application", 5060: "SIP", 5222: "XMPP", 5432: "PostgreSQL", 5601: "Kibana", 5672: "AMQP",
         5900: "VNC", 5984: "CouchDB", 5985: "Windows remote", 6379: "Redis", 6443: "Kubernetes", 7001: "WebLogic", 7443: "HTTPS", 8000: "HTTP", 8008: "HTTP", 8009: "AJP", 8080: "HTTP", 8081: "HTTP", 8088: "HTTP", 8090: "HTTP", 8443: "HTTPS", 8880: "Plesk", 8888: "aaPanel or HTTP", 9000: "PHP or Portainer",
         9090: "Prometheus", 9200: "Elasticsearch", 9443: "HTTPS", 10000: "Webmin", 11211: "Memcached", 15672: "RabbitMQ", 27017: "MongoDB", 7800: "aaPanel", 39000: "Web panel"}
ODD = (4123, 23917, 47801)  # nobody offers anything here: a network that answers for these answers for everything


def open_port(ip, port, wait=2.5):
    try:
        with socket.create_connection((ip, port), wait):
            return True
    except OSError:
        return False


def banner(ip, port):
    """What the service says about itself."""
    try:
        s = socket.create_connection((ip, port), 3)
        if USUAL.get(port) in ("HTTPS",) or port in (2083, 2087, 2096):
            c = ssl.create_default_context()
            c.check_hostname, c.verify_mode = False, ssl.CERT_NONE
            s = c.wrap_socket(s, server_hostname=None)
        s.settimeout(3)
        with s:
            if port not in (21, 22, 25, 110, 143, 465, 587, 2222, 3306):
                s.sendall(b"HEAD / HTTP/1.0\r\n\r\n")
            t = s.recv(600).decode("latin-1")
    except (OSError, ValueError):
        return ""
    m = re.search(r"(?im)^server:\s*(.+)$", t)
    return re.sub(r"[^\x20-\x7e]+", " ", m[1] if m else t.splitlines()[0] if t.strip() else "").strip()[:120]


def own(ip):
    with ThreadPoolExecutor(40) as ex:
        up = [p for p, y in zip(USUAL, ex.map(lambda p: open_port(ip, p), USUAL)) if y]
        return [{"ip": ip, "port": p, "service": USUAL[p], "product": b} for p, b in zip(up, ex.map(lambda p: banner(ip, p), up))]


def by_nmap(tool, ip):
    r = subprocess.run([tool, "-sT", "-Pn", "-n", "--top-ports", "300", "-T4", "--max-retries", "1", "--host-timeout", "150s", "-sV", "--version-light", "-oX", "-", ip], capture_output=True, timeout=200, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    out = []
    for p in ET.fromstring(r.stdout).iter("port"):
        if p.find("state").get("state") == "open":
            s = p.find("service")
            s = s.attrib if s is not None else {}
            out.append({"ip": ip, "port": int(p.get("portid")), "service": s.get("name", ""), "product": " ".join(filter(None, (s.get("product"), s.get("version"), s.get("extrainfo"))))[:120]})
    return out


def main(q):
    names = [n for n in q["hosts"] if re.fullmatch(r"[a-z0-9_.-]{3,253}", n)][:400]
    with ThreadPoolExecutor(24) as ex:
        hosts = [{"name": n, "ips": [i for i in got if re.fullmatch(r"[\d.]+", i)][:4]} for n, got in zip(names, ex.map(find, names))]
    wild = set(find("no-such-name-4711." + q["domain"])) if q.get("domain") else set()
    for h in hosts:  # a domain that answers for every name proves nothing about one of them
        h["any"] = bool(h["ips"]) and set(h["ips"]) <= wild
    ports, notes, tool = [], [], "Nmap" if q.get("nmap") else "Own check"
    for ip in q["ips"][:3]:
        if not is_public(ip):
            continue
        if all(open_port(ip, p, 4) for p in ODD):
            notes.append("%s: the network of this computer answers for every port, so no result is possible from here" % ip)
            continue
        got = None
        if q.get("nmap"):
            try:
                got = by_nmap(q["nmap"], ip)
            except (OSError, ET.ParseError, subprocess.TimeoutExpired, AttributeError):
                notes.append("Nmap gave no answer for %s, the own check was used" % ip)
        got = own(ip) if got is None else got
        ports += got
        if not got:
            notes.append("%s: no open port found" % ip)
    return {"hosts": hosts, "ports": ports, "notes": notes, "tool": tool}


if __name__ == "__main__":
    try:
        res = {"ok": True, **main(json.loads(sys.stdin.read()))}
    except Exception as e:
        res = {"ok": False, "error": "The check stopped: " + repr(e)[:200]}
    with open(sys.argv[-1], "w", encoding="utf-8") as f:
        json.dump(res, f)
