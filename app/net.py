"""One careful web request to a reference website.

https only, public addresses only (checked, then connected to exactly that address), at most three redirects, a size limit, and a
key is never carried to another website.
"""
import http.client
import socket
import ssl
import zlib
from urllib.parse import quote, urljoin, urlsplit

from . import rules
from .workers.proxy import is_public

AGENT = "cyber-patrolling (reference lookup)"


class Failed(Exception):
    """No usable answer: the reason and a one-line solution."""

    def __init__(self, error, fix):
        super().__init__(error)
        self.error, self.fix = error, fix


class _Pinned(http.client.HTTPSConnection):
    def __init__(self, host, port, ip, timeout):
        super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())
        self.ip = ip

    def connect(self):
        s = socket.create_connection((self.ip, self.port), self.timeout)
        self.sock = self._context.wrap_socket(s, server_hostname=self.host)


def fetch(url, headers=None, data=None, timeout=25, limit=4_000_000, auth=()):
    """(status, headers, bytes, final address). auth: header names that carry the key."""
    headers = {"User-Agent": AGENT, "Accept": "application/json, text/plain;q=0.8, text/html;q=0.7, */*;q=0.5", "Accept-Encoding": "gzip", **(headers or {})}
    first = rules.registrable(urlsplit(url).hostname or "")
    for _ in range(4):
        u = urlsplit(url)
        host = u.hostname
        if u.scheme != "https" or not host or u.username:
            raise Failed("The address does not start with https://.", "Use the https:// address of the website.")
        try:
            ips = list(dict.fromkeys(a[4][0] for a in socket.getaddrinfo(host, u.port or 443, type=socket.SOCK_STREAM)))
        except OSError:
            raise Failed("The website %s was not found." % host, "Check the spelling and the internet connection.")
        if not ips or not all(is_public(i) for i in ips):
            raise Failed("%s is an address inside a private network." % host, "Only public websites can be asked. Link an internal source as a database instead.")
        path = quote(u.path or "/", safe="/%:@!$&'()*+,;=~-._") + ("?" + quote(u.query, safe="/%:@!$&'()*+,;=~-._?") if u.query else "")
        err = None
        for ip in sorted(ips, key=lambda i: ":" in i)[:2]:
            con = _Pinned(host, u.port or 443, ip, timeout)
            try:
                con.request("POST" if data is not None else "GET", path, body=data, headers=headers)
                r = con.getresponse()
                body = r.read(limit + 1)
                break
            except (socket.timeout, TimeoutError):
                err = Failed("%s did not answer within %d seconds." % (host, timeout), "Nothing to do: it is asked again in the next run. If it stays, switch it off.")
                err.temporary = True
            except ssl.SSLError as e:
                err = Failed("%s has no valid certificate (%s)." % (host, getattr(e, "reason", "") or e), "Check the address. Do not send a key to this website.")
            except (OSError, http.client.HTTPException) as e:
                err = Failed("%s could not be reached (%s)." % (host, type(e).__name__), "Check the internet connection or firewall, then try again.")
                err.temporary = True
            finally:
                con.close()
        else:
            raise err
        if r.status in (301, 302, 303, 307, 308) and r.getheader("Location"):
            url = urljoin(url, r.getheader("Location"))
            if rules.registrable(urlsplit(url).hostname or "") != first:
                headers = {k: v for k, v in headers.items() if k not in auth}
                if data is not None or auth:
                    raise Failed("The website sent the question on to %s." % urlsplit(url).hostname, "Enter the final address of the website directly.")
            if r.status == 303:
                data = None
            continue
        if len(body) > limit:
            raise Failed("The answer is larger than %d MB." % (limit // 1_000_000), "Nothing to do: a name this common has too many results to be a useful lead.")
        if r.getheader("Content-Encoding") == "gzip":
            try:
                z = zlib.decompressobj(31)
                body = z.decompress(body, limit * 5)
            except zlib.error:
                raise Failed("The answer could not be unpacked.", "Try again later.")
        return r.status, {k.lower(): v for k, v in r.getheaders()}, body, url
    raise Failed("The website redirects too often.", "Enter the final address of the website directly.")
