"""Infrastructure correlation of a case, in nine groups, from four places: this app's own examinations, the linked databases,
the reference websites that are switched on, and the local intelligence lists.

Every connection has a confidence: weight of its kind times reliability of its source, combined in tuning.py.
How strong a connection is follows what investigators report as reliable (CORRELATION_RESEARCH.md): the same payment or contact
identifier, analytics account or private certificate is strong; one shared IP address or nameserver alone is weak, because
unrelated websites share hosting. Addresses of delivery networks and crowded hosting are counted, not listed.
"""
import json
import re
from collections import defaultdict
from difflib import SequenceMatcher

from . import intel, linkdb, profile, refs, rules, store, tuning

GROUPS = [("related", "Related domains", "Every connected domain once, the best supported first."),
          ("hosting", "Domains on common infrastructure", "On the same IP address. Weak alone: unrelated websites share hosting."),
          ("history", "IP and domain history", "Which domain was on which IP address, and when."),
          ("clusters", "Infrastructure clusters", "Joined when the confidence of a connection is high enough. The figure is that of the weakest connection that is needed."),
          ("ns", "Shared nameservers", "Large providers are left out. Weak alone."),
          ("cert", "Shared SSL certificates", "One certificate that names several domains, or the same certificate on several websites."),
          ("reg", "Shared registrant or registration pattern", "Only what the public record shows. Hidden registrants are never looked for."),
          ("pay", "Related payment infrastructure", "The same UPI ID, account, wallet or merchant."),
          ("link", "Redirects and page references", "One website sends visitors to the other or names it.")]
RANK = {"strong": 0, "medium": 1, "weak": 2}
CROWD = 40  # more domains than this on one address is shared hosting
OWN = {"Same IP address": "hosting", "Same nameserver": "ns", "Same TLS certificate": "cert", "Named in the same TLS certificate": "cert", "Registered together": "reg", "Same payment identifier": "pay", "Linked by redirect or page reference": "link"}
JOIN = {"Linked by redirect or page reference": "Redirects and page references", "Domains on common infrastructure": "Same IP address", "Shared SSL certificates": "Same TLS certificate"}
PAY = {"upi", "bank_account", "crypto_wallet", "gstin"}
TYPE = {"ip": "IP address", "nameserver": "nameserver", "certificate": "certificate", "domain": "domain", "upi": "UPI ID", "bank_account": "bank account", "crypto_wallet": "wallet", "gstin": "GSTIN", "phone": "phone", "email": "email", "social": "social media account", "registrant": "registrant"}
DB_GROUP = {"ip": "hosting", "nameserver": "ns", "certificate": "cert", "registrant": "reg", **{p: "pay" for p in PAY}}
DB_STRENGTH = {"ip": "medium", "nameserver": "weak", "registrant": "medium"}
PLAIN = set("online support service services login secure account verify update india official website store shop customer group digital trade trading".split())


def label(d):
    return rules.registrable(d).split(".")[0]


def similar(a, b):
    a, b = label(a), label(b)
    both = {w for w in set(a.split("-")) & set(b.split("-")) if len(w) > 3 and w not in PLAIN}
    return a != b and len(a) > 5 and (SequenceMatcher(None, a, b).ratio() >= .75 or len(both) > 1) or a == b and len(a) > 5


def unit(d):
    """One domain, or the full host below a platform where everybody has a subdomain."""
    r = rules.registrable(d)
    return d.removeprefix("www.") if r in refs.PLATFORMS or any(d.endswith("." + p) for p in refs.PLATFORMS) else r


class Build:
    def __init__(self, sites):
        self.sites, self.rows, self.edges, self.said, self.records, self.crowded = sites, {g: {} for g, _, _ in GROUPS}, defaultdict(list), [], {}, []
        self.bad = intel.similar_sites()
        self.known = {s["domain"]: s["id"] for s in store.rows("SELECT domain,id FROM sites ORDER BY id")}
        self.trust, self.t = {}, tuning.get()
        self.kind_of = {"This app": "app", **{r["name"]: "own" if r["own"] else tuning.OF.get(r["id"], "pdns") for r in refs.public()}, **{l["name"]: "db" for l in linkdb.public()}}

    def sure(self, es):
        """Confidence of a list of (relation, what, strength, source)."""
        return tuning.links([(KINDS.get(r, "together"), self.kind_of.get(src, "own"), factor(r, w, st)) for r, w, st, src in es if src], self.t)

    def trusted(self, d):
        if d not in self.trust:
            self.trust[d] = bool(intel.trusted(d)) or d in refs.PLATFORMS or d in rules.SOCIAL
        return self.trust[d]

    def add(self, group, site, other, what, strength, source, first="", last="", relation=""):
        """One fact. The same fact from another place only adds that place as a source."""
        other = unit(other) if other else ""
        if other and (other == unit(site["host"]) or other == site["domain"] or self.trusted(other)):
            return
        r = self.rows[group].setdefault((site["domain"], other, what), {"site_id": site["id"], "site": site["domain"], "other": other, "what": what, "strength": strength, "sources": [], "first": "", "last": "", "rel": relation or group})
        r["strength"] = min(r["strength"], strength, key=RANK.get)
        if source not in r["sources"]:
            r["sources"].append(source)
        r["first"], r["last"] = min(filter(None, (r["first"], first)), default=""), max(r["last"], last)
        if other:
            self.edges[site["domain"], other].append((relation or group, what, strength, source))

    def site(self, s):
        p = json.loads(s["profile"] or "{}")
        k = p.get("keys") or {}
        rel, facts = p.get("infrastructure") or {}, profile.facts(s["host"])
        info = facts[0] if facts else {}
        for h in profile.history(s["host"]):
            for ip in h["ips"]:
                self.add("history", s, "", ip, "weak", "This app", h["first_seen"][:10], h["last_seen"][:10])
                self.rows["history"][s["domain"], "", ip]["owner"] = ", ".join(filter(None, h["hosting"]))
        cert_names = k.get("san") or []
        for o in rel.get("related", []):
            for l in o["links"]:
                g = OWN.get(l["relation"])
                if g:
                    st = "weak" if g == "cert" and not o["site_id"] and len(cert_names) > 20 else l["strength"]
                    self.add(g, s, o["domain"], l["detail"] if l["detail"] != s["domain"] else "Named in the same certificate" if g == "cert" else "Named on the page or in a redirect", st, "This app", relation=l["relation"])
                else:
                    self.edges[s["domain"], o["domain"]].append((l["relation"], l["detail"], l["strength"], "This app"))
        self.dbs(s, k, info)
        self.websites(s, info)

    # ---- linked databases ----

    def dbs(self, s, k, info):
        reg = info.get("registration") or {}
        want = [("domain", s["domain"]), *[("ip", x) for x in k.get("ip", [])], *[("nameserver", x) for x in k.get("ns", [])], *[("certificate", x) for x in k.get("cert", [])], *[tuple(x.split(":", 1)) for x in k.get("pay", []) + k.get("contact", []) if ":" in x], *[("registrant", " ".join(x.lower().split())) for x in refs.registrant(info) if not reg.get("registrant_hidden")]]
        for t, v in dict.fromkeys(want):
            t = "email" if t == "registrant" and "@" in v else t
            n, rs = linkdb.find(t, v)
            if not n:
                continue
            for r in rs:
                e = self.records.setdefault(r["id"], {"link": r["name"], "row": r["row"], "shown": r["shown"], "domains": [d for d in r["domains"] if not self.trusted(d)][:10], "same": {}, "sites": []})
                e["same"].setdefault((TYPE.get(t, t), v), n)
                if s["domain"] not in e["sites"]:
                    e["sites"].append(s["domain"])
                for d in r["domains"]:
                    what = "Same %s %s" % (TYPE.get(t, t), v) if t != "domain" else "Named together in one earlier record"
                    if t in DB_GROUP:
                        self.add(DB_GROUP[t], s, d, what, DB_STRENGTH.get(t, "strong"), r["name"], relation="Same " + TYPE.get(t, t))
                    elif d != s["domain"] and not self.trusted(d):
                        self.edges[s["domain"], d].append(("Named in one earlier record" if t == "domain" else "Same " + TYPE.get(t, t), "" if t == "domain" else v, "medium" if t == "domain" else "strong", r["name"]))

    # ---- reference websites ----

    def websites(self, s, info):
        me = unit(s["host"])
        born = refs.day(((info.get("registration") or {}).get("created") or "")[:10])
        for kind, v in refs.questions(s, True):
            got = refs.answers(kind, v)
            here = defaultdict(lambda: {"first": "", "last": "", "src": set()})  # everybody on one address, over all websites
            for a in got:
                for f in a["found"]:
                    d, k, src = f.get("d") or "", f["k"], a["name"]
                    x = unit(d) if d else ""
                    if k == "ip" and x == me:
                        self.add("history", s, "", f["ip"], "weak", src, f.get("first", ""), f.get("last", ""))
                    elif k == "ip" and kind == "ip" and x and f["ip"] == v:
                        h = here[x]
                        h["first"], h["last"] = min(filter(None, (h["first"], f.get("first", ""))), default=""), max(h["last"], f.get("last", ""))
                        h["src"].add(src)
                    elif k == "nsh" and x == me:
                        self.add("history", s, "", "Nameserver " + f["ns"], "weak", src, f.get("first", ""), f.get("last", ""))
                    elif k == "ns":
                        here[x]["src"].add(src)
                    elif k == "cert":
                        for n in dict.fromkeys(map(unit, f.get("names", []))):
                            self.add("cert", s, n, "Named in the same certificate", "weak" if f.get("many") else "strong", src, f.get("first", ""), f.get("last", ""), "Same TLS certificate")
                    elif k == "reg":
                        here[x]["src"].add(src)
                        here[x]["first"] = f.get("first", "")
                    elif k == "redirect":
                        self.add("link", s, d, "Redirect to it" if f["way"] == "to" else "Redirect from it", "medium", src, f.get("first", ""), f.get("last", ""))
                    elif k == "link":
                        self.add("link", s, d, "Its page loads or names this domain", "weak", src, f.get("first", ""), f.get("last", ""))
                    elif k == "seen":
                        if x != me and not self.trusted(x):
                            self.edges[s["domain"], x].append(("Named together", src, "weak", src))
                    elif k in ("verdict", "fact") and (k == "verdict" or kind in ("ip", "net")):
                        t = {"site_id": s["id"], "site": s["domain"], "about": v, "source": src, "bad": bool(f.get("bad")), "text": f["text"], "time": a["time"]}
                        if t not in self.said:
                            self.said.append(t)
            here.pop(me, None)
            here = {d: h for d, h in here.items() if d and not self.trusted(d)}
            keep = {d for d in here if similar(d, me) or d in self.known or d in self.bad}
            what = {"ip": "IP address " + v, "ns": "Nameserver " + v, "reg": "Registrant " + v}.get(kind)
            if len(here) > CROWD:
                self.crowded.append({"site_id": s["id"], "site": s["domain"], "what": what, "total": len(here), "listed": len(keep)})
            for d in here if len(here) <= CROWD else keep:
                h = here[d]
                if kind == "ip":
                    if born and h["last"] and h["last"] < born and d not in keep:
                        continue  # left the address before this website existed
                    for src in sorted(h["src"]):
                        self.add("hosting", s, d, what, "medium" if len(here) <= 5 else "weak", src, h["first"], h["last"], "Same IP address")
                else:
                    for src in sorted(h["src"]):
                        self.add("ns" if kind == "ns" else "reg", s, d, what, "weak" if kind == "ns" else "medium", src, h["first"], "", "Same nameserver" if kind == "ns" else "Same registrant")

    # ---- the merged view ----

    def finish(self):
        for (a, d), es in self.edges.items():
            if similar(a, d):
                es.append(("Similar name", "%s and %s" % (a, d), "weak", "This app"))
        best, join, mine = [], [], {s["domain"] for s in self.sites}
        pairs = defaultdict(list)
        for (a, d), es in self.edges.items():  # A with B and B with A are one connection
            pairs[(a, d) if d not in mine or a < d else (d, a)] += es
        titles = {g: t for g, t, _ in GROUPS}
        for (a, d), es in pairs.items():
            kinds = {}
            for r, w, st, _ in es:
                kinds[r] = max(kinds.get(r, 0), self.sure([x for x in es if x[0] == r]))
            pc = self.sure(es)
            level = tuning.strength(pc, self.t)
            best.append({"site_id": next(s["id"] for s in self.sites if s["domain"] == a), "site": a, "other": d, "other_id": self.known.get(d), "listed": sorted(self.bad.get(d, ())), "strength": level, "confidence": pc, "n": len(kinds),
                         "reasons": reasons(es, titles), "sources": sorted({x for *_, x in es if x})})
            if pc >= self.t["limits"]["cluster"]:
                join.append((pc, a, d, list(kinds)))
        best.sort(key=lambda r: (-r["confidence"], not r["listed"], r["other"]))
        parent = {}

        def root(x):
            parent.setdefault(x, x)
            while parent[x] != x:
                x = parent[x]
            return x
        why, least = defaultdict(set), {}

        def meet(a, d, pc):  # the strongest connections come first, so the last one that joins two parts is the weakest that is needed
            a, d = root(a), root(d)
            if a != d:
                parent[d] = a
                least[a] = min(least.get(a, 99), least.get(d, 99), pc)
        for g in profile.clusters():
            ds = [d["domain"] for d in g["domains"]]
            if set(ds) & mine:
                for d in ds[1:]:
                    meet(ds[0], d, g["confidence"])
                for d in ds:
                    why[d] |= {l["relation"] for l in g["links"]}
        for pc, a, d, ks in sorted(join, key=lambda j: -j[0]):
            meet(a, d, pc)
            why[a] |= set(ks)
        groups = defaultdict(set)
        for d in list(parent):
            groups[root(d)].add(d)
        names = dict((g, t) for g, t, _ in GROUPS)
        clusters = [{"domains": [{"domain": d, "site_id": self.known.get(d), "listed": sorted(self.bad.get(d, ()))} for d in sorted(ds, key=lambda d: (d not in mine, d))], "confidence": least.get(root(next(iter(ds))), 0), "joined": sorted({JOIN.get(names.get(w, w), names.get(w, w)) for d in ds for w in why[d]})} for ds in groups.values() if len(ds) > 1]
        for g, rs in self.rows.items():
            for r in rs.values():
                rel = r.pop("rel")
                srcs = [self.kind_of.get(x, "own") for x in r["sources"]]
                r["confidence"] = round(100 * tuning.together(self.t["sources"][x] / 100 for x in srcs)) if g == "history" else self.sure([(rel, r["what"], r["strength"], x) for x in r["sources"]])
                r["strength"] = tuning.strength(r["confidence"], self.t)
        order = lambda rs: sorted(rs, key=lambda r: (r["site"], -r["confidence"], r["other"], r["what"]))
        out = {g: order(self.rows[g].values()) for g in self.rows}
        out["history"].sort(key=lambda r: (r["site"], r["last"]), reverse=True)
        for r in out["hosting"] + out["ns"] + out["cert"] + out["reg"] + out["pay"] + out["link"]:
            r["other_id"] = self.known.get(r["other"])
        out["related"], out["clusters"] = best, sorted(clusters, key=lambda c: -len(c["domains"]))
        return out


KINDS = {"Same IP address": "ip", "hosting": "ip", "Same nameserver": "ns", "ns": "ns", "Same TLS certificate": "cert", "Named in the same TLS certificate": "cert", "Same certificate": "cert", "cert": "cert",
         "Registered together": "born", "Same registrant": "reg", "reg": "reg", **dict.fromkeys(("Same payment identifier", "Same UPI ID", "Same bank account", "Same wallet", "Same GSTIN", "pay"), "pay"),
         **dict.fromkeys(("Same contact", "Same phone", "Same email", "Same social media account"), "contact"), "Same analytics or chat account": "track", "Same website icon": "icon",
         "Linked by redirect or page reference": "link", "link": "link", "Similar page text": "text", "Similar name": "name", "Named together": "together", "Named in one earlier record": "record"}


def factor(rel, what, st):
    """Less than 1 for a poorer case of the same kind: a crowded address, a certificate with many names, a text that is only partly alike."""
    k = KINDS.get(rel)
    if k == "text":
        m = re.match(r"(\d+)%", what)
        return int(m[1]) / 100 if m else .5
    return {"ip": .5, "cert": .3, "link": .4}.get(k, 1) if st == "weak" else 1


def reasons(es, titles):
    """One line per kind of connection: "Same UPI ID: a, b and 2 more"."""
    by = defaultdict(list)
    for r, w, _, _ in es:
        head = next((h for h in ("Same UPI ID", "Same bank account", "Same wallet", "Same GSTIN", "Same phone", "Same email", "Same social media account", "Same nameserver", "Same IP address", "Same certificate", "Same registrant") if w.startswith(h + " ")), None)
        w, r = (w[len(head) + 1:], head) if head else (w, titles.get(r, r))
        w = re.sub(r"^(?:IP address|Nameserver|Registrant) ", "", w)
        if head and "pay" in r.lower():
            r = head
        if not w:
            by[r]
        elif w not in by[r]:
            by[r].append(w)
    pay = by.pop("Same payment identifier", [])
    known = {re.sub(r"^\w+:", "", x) for k, v in by.items() if k != "Same contact" for x in v}
    pay = [x for x in dict.fromkeys(re.sub(r"^\w+:", "", y) for x in pay for y in x.split(", ")) if x not in known]
    if pay:
        by["Same payment identifier"] = pay
    if "Same contact" in by:
        rest = [x for x in dict.fromkeys(re.sub(r"^\w+:", "", y) for x in by.pop("Same contact") for y in x.split(", ")) if x not in known]
        if rest:
            by["Same contact"] = rest
    return [r if not v else "%s: %s%s" % (r, ", ".join(v[:3]), " and %d more" % (len(v) - 3) if len(v) > 3 else "") for r, v in by.items()]


def state(sites):
    """What each kind of question could be answered at all, so that an empty group is never mistaken for a clean result."""
    want = {q for s in sites for q in refs.questions(s, True)}
    out = []
    for r in refs.public():
        if not r["enabled"]:
            continue
        s = refs.built(refs.row(r["id"]))
        ask = [(k, v) for k, v in want if k in s["asks"]]
        have = {(a["kind"], a["value"]): a for a in store.rows("SELECT kind,value,state,note,time FROM ref_answers WHERE source=?", r["id"])}
        ok = [have[q] for q in ask if q in have and have[q]["state"] == "ok"]
        out.append({"name": r["name"], "asked": len(ask), "answered": len(ok), "last": max((a["time"] for a in ok), default=None), "waiting": min(r["waiting"], len(ask) - len(ok)), "error": r["error"], "fix": r["fix"]})
    skipped = [s["host"] for s in sites if not refs.questions(s)]
    return {"websites": out, "skipped": skipped, "off": sum(not r["enabled"] for r in refs.public()), "databases": [{k: l[k] for k in ("name", "enabled", "state", "records", "synced", "error", "fix")} for l in linkdb.public()]}


def case(sites):
    b = Build(sites)
    for s in sites:
        if s["profile"] and s["profile"] != "{}":
            b.site(s)
    g = b.finish()
    return {"groups": [{"key": k, "title": t, "help": h, "rows": g[k][:400], "total": len(g[k])} for k, t, h in GROUPS], "said": b.said, "records": sorted(({**r, "same": [{"type": t, "value": v, "total": n} for (t, v), n in r["same"].items()]} for r in b.records.values() if any(t != "nameserver" for t, _ in r["same"])), key=lambda r: (-len(r["same"]), r["link"], r["row"]))[:200], "crowded": b.crowded, "state": state(sites), "open": refs.open_questions(sites)}


def flat(sites):
    """Rows for the Excel, CSV and PDF outputs: one per connection."""
    c = case(sites)
    out = []
    for g in c["groups"]:
        for r in g["rows"]:
            if g["key"] in ("related", "clusters"):
                continue
            out.append([g["title"], r["site"], r["other"], r["what"], r["first"], r["last"], "%d%% %s" % (r["confidence"], r["strength"]), ", ".join(r["sources"])])
    return c, out
