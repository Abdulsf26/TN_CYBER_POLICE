"""Quick check of red flags that no practice website shows. Uses a copy of a data folder: PATROL_DATA=copy python tests/check_flags.py"""
import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import knowledge, profile, scoring, store

store.init()
site = store.one("SELECT * FROM sites WHERE host='lotus-trade.test' AND url LIKE 'http:%' AND profile<>'{}' LIMIT 1")
ev0, info0, brands, pay0 = profile.prepare(site)
OPT = dict.fromkeys(("intel", "infra", "payment", "risk", "classify"), True)
save, bad = store.update, 0
store.update = lambda *a, **k: None  # nothing is written


def flags(change):
    ev, info, pay = copy.deepcopy(ev0), copy.deepcopy(info0), copy.deepcopy(pay0)
    change(ev, info, pay)
    profile.prepare = lambda s: (ev, info, brands, pay)
    return {f["id"]: f for f in profile.analyse(site, OPT)["flags"]}


def ok(what, good, seen=""):
    global bad
    bad += not good
    print("PASS " if good else "FAIL ", what, "" if good else seen)


def ips(n, ttl):
    def f(ev, info, pay):
        info["practice"] = False
        info["ttl"], info["ips"] = ttl, [{"ip": "198.51.100.%d" % i, "asn": "AS%d" % (64500 + i)} for i in range(n)]
    return f


def upi(*v):
    def f(ev, info, pay):
        pay["ids"] = [{"type": "upi", "value": x, "kind": profile.upi_kind(x), "in_text": True, "in_qr": False} for x in v]
        pay["present"] = True
    return f


def cert(**kw):
    def f(ev, info, pay):
        info["practice"] = False
        info["tls"] = {"issuer": "Test CA", "valid_from": "2026-01-01", "valid_to": "2030-01-01", "names": [], **kw}
        if ev["rec"]:
            ev["rec"].update(final_url="https://lotus-trade.test/", scheme="HTTPS")
    return f


x = flags(ips(5, 60))["d_dns_change"]
ok("Addresses in five networks with a life of 60 seconds are flagged as rotating", x["state"] == "hit" and "networks" in x["reason"], x)
x = flags(ips(1, 60))["d_dns_change"]
ok("A short life alone is not", x["state"] != "hit", x)
x = flags(upi("tradehub@okaxis"))["p_inconsistent"]
ok("An investment offer that takes money at an ordinary UPI ID is flagged", x["state"] == "hit" and "SEBI" in x["reason"], x)
x = flags(upi("abc.brk@validhdfc"))["p_inconsistent"]
ok("A SEBI-validated UPI ID is not", "SEBI" not in x["reason"], x)
x = flags(upi("9876543210@ybl"))["p_personal"]
ok("A mobile number as UPI ID is a person", x["state"] == "hit", x)
x = flags(upi("shop.rzp@axisbank"))["p_personal"]
ok("A gateway's merchant ID is not", x["state"] != "hit" or "shop.rzp" not in x["reason"], x)
x = flags(cert(valid_to="2026-01-31"))["d_tls"]
ok("An expired certificate is flagged", x["state"] == "hit" and "expired" in x["reason"], x)
x = flags(cert(self_signed=True))["d_tls"]
ok("A self-made certificate is flagged", x["state"] == "hit" and "own certificate" in x["reason"], x)
k, fl = knowledge.get(), list(flags(lambda *a: None).values())
hits = [f["id"] for f in fl if f["state"] == "hit"]
a, b, c = scoring.score(k, fl), scoring.score(k, fl, hits[:3]), scoring.score(k, fl, confirmed=hits)
ok("Rejecting flags lowers the score, confirming raises it, 100 is never reached", b["percent"] < a["percent"] <= c["percent"] < 100, (a["percent"], b["percent"], c["percent"]))
na = [{**f, "state": "na"} if f["state"] == "clear" else f for f in fl]
d = scoring.score(k, na)
ok("Criteria that could not be checked change the percentage, not the strength of the evidence", d["percent"] == a["percent"] and d["applicable"] == a["flags"], d)
ok("No flag: score 0", scoring.score(k, fl, hits)["percent"] == 0)
sys.exit(bool(bad))
