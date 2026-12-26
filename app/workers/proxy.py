"""Mandatory outbound proxy: the browser's only way to the web.

Every connection (page, redirect, asset) is resolved here, every address is checked, and the socket is opened to the
checked address itself, so a DNS answer cannot change between check and use. Private, loopback, link-local, metadata and
other reserved ranges are refused. An optional upstream route (http:// or socks5://) gives the job a different exit IP.
"""
import base64
import http.client
import ipaddress
import json
import socket
import socketserver
import ssl
import threading
import time
from urllib.parse import quote, unquote, urlsplit

NAT64 = ipaddress.ip_network("64:ff9b::/96")


def is_public(ip):
    ip = ipaddress.ip_address(ip)
    if ip.version == 6:
        inner = ip.ipv4_mapped or ip.sixtofour or (ipaddress.ip_address(int(ip) & 0xFFFFFFFF) if ip in NAT64 else None)
        if ip.teredo:
            return False
        if inner:
            return is_public(str(inner))
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def public_names(host):
    """Ask two public name services over https, by their fixed addresses. (addresses, what they say); (None, '') when neither answers."""
    said = ""
    for ip, name, path in (("1.1.1.1", "Cloudflare", "/dns-query"), ("8.8.8.8", "Google", "/resolve")):
        c = http.client.HTTPSConnection(ip, timeout=6, context=ssl.create_default_context())
        try:
            c.request("GET", "%s?name=%s&type=A" % (path, quote(host, safe="")), headers={"Accept": "application/dns-json"})
            r = json.loads(c.getresponse().read(100_000))
            ips = [a["data"] for a in r.get("Answer", []) if a.get("type") == 1]
            if ips:
                return ips, name
            if r.get("Status") in (0, 3):
                said = "%s: %s" % (name, "the name does not exist" if r["Status"] == 3 else "the name has no address")
                break  # a clear answer needs no second one
        except (OSError, ValueError, KeyError, http.client.HTTPException):
            continue
        finally:
            c.close()
    return ([], said) if said else (None, "")


class Refused(Exception):
    def __init__(self, reason, detail=""):
        super().__init__(detail or reason)
        self.reason = reason


def recv_exact(s, n):
    b = b""
    while len(b) < n:
        x = s.recv(n - len(b))
        if not x:
            raise OSError("route closed the connection")
        b += x
    return b


class Guard:
    def __init__(self, route="direct", demo=None, max_bytes=200 * 1024 * 1024, timeout=20, second=False):
        self.route, self.demo, self.left, self.timeout = route, demo or {}, max_bytes, timeout
        self.second, self.asked = second, {}  # second: ask a public name service when the own one knows nothing
        self.log, self.lock = [], threading.Lock()

    def note(self, **k):
        with self.lock:
            if len(self.log) < 5000:
                self.log.append({"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **k})

    def resolve(self, host, port):
        host = host.strip("[]").rstrip(".").lower()
        if host in self.demo:
            return [self.demo[host][0]], self.demo[host][1], True
        if port not in (80, 443) and port < 1024:
            raise Refused("blocked_port", "port %d is not allowed" % port)
        try:
            ips = list(dict.fromkeys(i[4][0].split("%")[0] for i in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)))
        except (socket.gaierror, UnicodeError) as e:
            temporary = getattr(e, "errno", None) == getattr(socket, "EAI_AGAIN", -3)
            ips, said = self.elsewhere(host)
            if not ips:
                raise Refused("dns_failure", "name lookup failed%s: %s%s" % (" (temporary)" if temporary and not said else "", e, ". " + said if said else ""))
        bad = [i for i in ips if not is_public(i)]
        if bad:
            raise Refused("blocked_address", "%s points to a private or reserved address (%s)" % (host, bad[0]))
        return ips, port, False

    def elsewhere(self, host):
        if not self.second or "." not in host or host.rsplit(".", 1)[-1] in ("test", "invalid", "example", "local", "localhost", "internal", "onion") or len(self.asked) > 20 and host not in self.asked:
            return None, ""
        if host not in self.asked:
            self.asked[host] = public_names(host)
        return self.asked[host]

    def connect(self, host, port):
        try:
            ips, p, demo = self.resolve(host, port)
        except Refused as e:
            self.note(host=host, port=port, decision="blocked" if e.reason.startswith("blocked") else "failed", reason=e.reason, detail=str(e))
            raise
        err = None
        for ip in ips[:4]:
            try:
                s = socket.create_connection((ip, p), self.timeout) if demo or self.route == "direct" else self.via(ip, p)
                self.note(host=host, port=port, ip=ip, decision="allowed", route="demo" if demo else route_label(self.route))
                return s
            except (OSError, Refused) as e:
                err = e
        reason = "timeout" if isinstance(err, socket.timeout) else err.reason if isinstance(err, Refused) else "connection_failed"
        self.note(host=host, port=port, ip=ips[0], decision="failed", reason=reason, detail=str(err))
        raise Refused(reason, str(err))

    def via(self, ip, port):
        u = urlsplit(self.route)
        try:
            s = socket.create_connection((u.hostname, u.port), self.timeout)
        except OSError as e:
            raise Refused("route_failed", "exit route not reachable: %s" % e)
        user, pw = unquote(u.username or ""), unquote(u.password or "")
        try:
            if u.scheme == "http":
                h = "[%s]" % ip if ":" in ip else ip
                auth = "Proxy-Authorization: Basic %s\r\n" % base64.b64encode(("%s:%s" % (user, pw)).encode()).decode() if user else ""
                s.sendall(("CONNECT %s:%d HTTP/1.1\r\nHost: %s:%d\r\n%s\r\n" % (h, port, h, port, auth)).encode())
                head = b""
                while b"\r\n\r\n" not in head and len(head) < 65536:
                    head += recv_exact(s, 1)
                if head.split(b" ", 2)[1][:3] != b"200":
                    raise Refused("route_failed", "exit route answered " + head.split(b"\r\n")[0].decode("latin-1"))
            else:
                s.sendall(b"\x05\x01\x02" if user else b"\x05\x01\x00")
                m = recv_exact(s, 2)[1]
                if m == 2 and user:
                    a, b = user.encode(), pw.encode()
                    s.sendall(bytes([1, len(a)]) + a + bytes([len(b)]) + b)
                    if recv_exact(s, 2)[1]:
                        raise Refused("route_failed", "exit route refused the login")
                elif m:
                    raise Refused("route_failed", "exit route wants another login method")
                a = ipaddress.ip_address(ip)
                s.sendall(b"\x05\x01\x00" + (b"\x01" if a.version == 4 else b"\x04") + a.packed + port.to_bytes(2, "big"))
                r = recv_exact(s, 4)
                if r[1]:
                    raise Refused("route_failed", "exit route could not connect (code %d)" % r[1])
                recv_exact(s, {1: 4, 4: 16, 3: 0}[r[3]] + 2 if r[3] != 3 else recv_exact(s, 1)[0] + 2)
            return s
        except BaseException:
            s.close()
            raise

    def spend(self, n):
        with self.lock:
            self.left -= n
            return self.left > 0


def route_label(route):
    """Route without its password, safe for logs."""
    if route == "direct":
        return route
    u = urlsplit(route)
    return "%s://%s:%s" % (u.scheme, u.hostname, u.port)


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        g, c = self.server.guard, self.request
        c.settimeout(60)
        try:
            head = b""
            while b"\r\n\r\n" not in head:
                x = c.recv(65536)
                if not x or len(head) > 262144:
                    return
                head += x
            head, rest = head.split(b"\r\n\r\n", 1)
            lines = head.split(b"\r\n")
            method, target, _ = lines[0].decode("latin-1").split(" ", 2)
            if method == "CONNECT":
                u = urlsplit("//" + target)
                up = g.connect(u.hostname, u.port or 443)
                c.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                if rest:
                    up.sendall(rest)
            else:
                u = urlsplit(target)
                if u.scheme != "http" or not u.hostname:
                    raise Refused("blocked_scheme", "only http and https are allowed")
                up = g.connect(u.hostname, u.port or 80)
                path = (u.path or "/") + ("?" + u.query if u.query else "")
                drop = (b"proxy-connection", b"connection", b"proxy-authorization")
                keep = [l for l in lines[1:] if l.split(b":", 1)[0].strip().lower() not in drop]
                up.sendall(b"\r\n".join([("%s %s HTTP/1.1" % (method, path)).encode("latin-1"), *keep, b"Connection: close"]) + b"\r\n\r\n" + rest)
        except Refused as e:
            self.fail(c, e.reason, str(e))
            return
        except (OSError, ValueError, TypeError):
            return
        try:
            self.pipe(c, up)
        finally:
            up.close()

    @staticmethod
    def fail(c, reason, detail):
        body = ("Capture proxy: %s. %s" % (reason, detail)).encode("utf-8", "replace")
        try:
            c.sendall(b"HTTP/1.1 502 Proxy refused\r\nX-Patrol-Proxy: %s\r\nContent-Type: text/plain\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % (reason.encode(), len(body)) + body)
        except OSError:
            pass

    def pipe(self, a, b):
        g = self.server.guard

        def one(src, dst):
            try:
                while True:
                    x = src.recv(65536)
                    if not x or not g.spend(len(x)):
                        break
                    dst.sendall(x)
            except OSError:
                pass
            for s in (src, dst):
                try:
                    s.shutdown(socket.SHUT_RDWR if s is dst else socket.SHUT_RD)
                except OSError:
                    pass
        a.settimeout(90)
        b.settimeout(90)
        t = threading.Thread(target=one, args=(a, b), daemon=True)
        t.start()
        one(b, a)
        t.join(5)


class Server(socketserver.ThreadingTCPServer):
    daemon_threads, allow_reuse_address, request_queue_size = True, False, 128


def start(guard):
    s = Server(("127.0.0.1", 0), Handler)
    s.guard = guard
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, s.server_address[1]
