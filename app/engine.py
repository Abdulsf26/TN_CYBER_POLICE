"""Which of the 21 website types is this? Twelve inputs, each with a ceiling, added up as log-odds.

Two questions are answered separately (reasons and sources: NOTES.txt):
  1. harmful or not   H = start + sum over inputs of trust x ceiling(sum of its signs);  P = 1 / (1 + e^-H)
  2. which type       S = sum over inputs of trust x ceiling(sum of its signs);          P = softmax(S)
A sign is {"k": key, "say": words for the officer, "h": points for harmful, "t": {type: points}}.
score() is a pure function of the signs and of what officers taught, so a result can always be calculated again.
"""
import functools
import json
import math
import re
import zlib

from . import config, rules

INPUTS = {  # id: (name, ceiling for the type, ceiling for harmful)
    "story": ("NCRP complaint narrative", 1.6, .8),
    "url": ("URL and domain name", 1.8, 1.5),
    "content": ("Website content", 2.6, 1.0),
    "words": ("Keywords and language analysis", 3.0, 1.5),
    "structure": ("Page structure", 1.6, 1.8),
    "forms": ("Forms and input fields", 3.0, 2.5),
    "payment": ("Payment mechanisms", 2.2, 2.2),
    "domain": ("Domain age and registration", .6, 1.2),
    "infra": ("Infrastructure correlation", 1.6, 1.8),
    "lists": ("Blacklists and threat intelligence", 1.6, 3.5),
    "similar": ("Similarity with websites already classified", 3.0, 2.8),
    "history": ("Earlier cases and decisions", 3.5, 3.5)}
UNSCORED = ("other", "undetermined", "benign")
BROAD = {"fake", "impersonation", "landing", "fraud_payment"}  # true for many frauds: only named when nothing more exact fits
START = -.4       # a website named in a complaint is neither presumed guilty nor innocent
HARM_WORDS = 1.0  # strength of word models for "harmful"; more flags genuine pages
SHARP = 1.15      # how quickly a lead in points becomes certainty
LIMITS = {"harm": .6, "benign": .3, "type": .4, "least": 1.0, "also": .15}
FLAG_INPUT = {"d_recent": "domain", "d_privacy": "domain", "d_tls": "domain", "d_lookalike": "url", "d_blacklist": "lists", "i_action": "lists", "i_blacklisted": "infra", "c_similar": "similar", "c_phish": "structure",
              "c_sensitive": "forms", "c_login": "forms", "c_redirect": "url", "i_complaints": "history", "i_reports": "history", "i_payment": "history", "i_similar": "similar"}
FIRM = {"d_blacklist", "i_action", "i_reports", "i_payment"}  # evidence from records: learning may lower it only a little
INSTITUTION = re.compile(r"\.(?:edu|gov|mil|(?:gov|nic|ac|edu|res|mil)\.in|(?:gov|ac)\.uk|(?:gov|edu)\.(?:au|sg))$")
FIELDS = [  # what a form asks for tells what it is after. Looked for in every input field, also outside a form.
    (r"\botp\b|one.?time", "a one-time password (OTP)", 1.2, {"fake_bank": .9, "phishing": 1.0}),
    (r"\bcvv|card.?(?:no|num)|expiry", "card details", 1.0, {"fake_bank": .7, "phishing": .8, "fake_shop": .3}),
    (r"upi.?pin|\bmpin|atm.?pin|\bt?pin\b(?!.?code)", "a PIN", 1.6, {"fake_bank": 1.0, "phishing": .8}),
    (r"net.?bank|customer.?id|user.?id|account.?(?:no|num)", "bank access or account details", .8, {"fake_bank": 1.1, "phishing": .5}),
    (r"aadha+r|\bpan\b|pan.?(?:no|card|num)", "Aadhaar or PAN", .7, {"fake_gov": .7, "fake_loan": .5, "fake_bank": .4}),
    (r"loan|emi\b|monthly.?income|salary", "loan amount or income", .3, {"fake_loan": 1.5}),
    (r"resume|\bcv\b|qualification|experience", "a resume or qualification", .1, {"fake_job": 1.5}),
    (r"seed|recovery.?phrase|private.?key|wallet.?(?:address|phrase|key|password|id\b|pin)|(?:connect|import|restore) (?:your |a )?wallet", "a wallet, recovery phrase or key", .9, {"crypto": 1.6}),
    (r"pass(?:word|wd|code)", "a password", .3, {"phishing": .5, "fake_social": .4}),
    (r"screenshot|utr\b|transaction.?id", "a payment screenshot or transaction number", .8, {"fraud_payment": 1.0, "fake_invest": .3})]
SECTOR = {"bank": {"fake_bank": 2.2, "phishing": .5}, "government": {"fake_gov": 2.6}, "social": {"fake_social": 2.4, "phishing": .3}, "service": {"fake_service": 1.8, "impersonation": .4}, "shopping": {"fake_shop": 1.4, "impersonation": .4}, "investment": {"fake_invest": 1.4, "impersonation": .3}}
TOPIC = {  # words in the domain name. The path is left out on purpose: it misled published models.
    "fake_loan": "loan|lend|rin|cash", "fake_job": "job|career|recruit|hiring|naukri|task|earn", "fake_invest": "trade|trading|invest|forex|capital|stock|wealth|demat|profit", "crypto": "coin|crypto(?!g|log|zo|nym|sys|spor|bio)|btc|usdt|token|defi|wallet|nft|swap",
    "gambling": "bet|casino|satta|matka|rummy|lottery|777|teenpatti|poker", "fake_shop": "shop|store|sale|deal|mart|outlet|offer", "fake_support": "care|support|helpline|helpdesk|refund|customer", "fake_gov": "gov|yojana|sarkari|echallan|incometax|passport|aadhaar|pmkisan",
    "fake_bank": "bank|kyc|netbanking|yono|creditcard", "fake_social": "instagram|facebook|telegram|whatsapp", "landing": "prize|winner|reward|lucky|gift", "fake_service": "courier|parcel|travel|hotel|gas|electricity|bijli", "malware": "apk|download"}
STORY_SHARE = {"fraud_payment": .25, "fake_bank": .5, "phishing": .6, "illegal": .8}  # every victim mentions a bank or UPI


# ---- word models (weights only, trained on public data; see NOTES.txt) ----

@functools.lru_cache(4)
def model(name):
    p = config.ROOT / "app" / "defaults" / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def tokens(text, most=700):
    w = re.findall(r"(?:[^\W\d_]|[\u0900-\u0963\u0980-\u0dff]){3,20}", (text or "").lower())[:most]
    return set(w) | {a + " " + b for a, b in zip(w, w[1:])}


def read_words(name, text, strength, src, share=None, top=8):
    """Signs from a linear word model: one per telling word. Centred, so a word counts for a type only against the others."""
    m = model(name)
    if not m:
        return []
    known = [w for w in tokens(text) if w in m["weights"]]
    if len(known) < 4:
        return []
    n, cl, out = math.sqrt(len(known)), m["classes"], []
    for w in known:
        v = [x / n * strength for x in m["weights"][w]]
        mid = sum(v) / len(v)
        t = {c: round((x - mid) * (share or {}).get(c, 1), 3) for c, x in zip(cl, v) if c not in UNSCORED}
        out.append({"k": "%s:%s" % (src, w), "say": '"%s"' % w, "h": round(m["harm"][w] / n * HARM_WORDS, 3) if "harm" in m and w in m["harm"] else 0, "t": t, "_": max(t.values())})
    out.sort(key=lambda s: -s["_"])
    keep, rest = out[:top], out[top:]
    add = {c: round(sum(s["t"].get(c, 0) for s in rest), 3) for c in cl if c not in UNSCORED}
    keep.append({"k": None, "say": "%d other words together" % len(rest), "h": round(sum(s["h"] for s in rest), 3), "t": add})
    for s in keep:
        s.pop("_", None)
        s["t"] = {c: x for c, x in s["t"].items() if abs(x) >= .02}
    return keep


# ---- page structure ----

TAG = re.compile(r"<(/?)([a-z][a-z0-9]*)\b", re.I)
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


def skeleton(page):
    """Fingerprint of how a page is built, without its words: runs of 4 tags with their depth. Text and pictures of a kit
    are changed quickly, its frame is not. The upper levels count more: they are taken twice."""
    page = re.sub(r"(?is)<(script|style|svg|noscript)\b.*?</\1\s*>|<!--.*?-->", " ", (page or "")[:1_500_000])
    deep, path = 0, []
    for end, tag in TAG.findall(page):
        tag = tag.lower()
        if end:
            deep = max(0, deep - (tag not in VOID))
            continue
        path.append("%s%d" % (tag, min(deep, 12)))
        deep += tag not in VOID
    if len(path) < 25:  # too little to be recognised by
        return []
    runs = {" ".join(path[i:i + 4]) for i in range(len(path) - 3)}
    high = [p for p in path if int(re.search(r"\d+$", p)[0]) <= 5]
    runs |= {"high " + " ".join(high[i:i + 4]) for i in range(len(high) - 3)}
    return sorted(zlib.crc32(r.encode()) for r in runs)[:200]


# ---- signs of each input ----

def names_in(host):
    own = rules.registrable(host)
    return host[:-len(own)] + own.split(".")[0], own


def collect(c, hits, flags, near):
    """All signs of a website. c is the analysis context, near = websites an officer has already decided."""
    S, note = {k: [] for k in INPUTS}, {}

    def add(src, key, say, h=0, t=None):
        if not any(s["k"] == key for s in S[src]):
            S[src].append({"k": key, "say": say, "h": round(h, 3), "t": {a: round(b, 3) for a, b in (t or {}).items() if a not in UNSCORED}})
    rec, page = c.ev["rec"], c.where["page"]
    # red flags speak for "harmful", with weight and confidence. The wording of a page counts here, not in the word model.
    for f in flags:
        if f["state"] == "hit":
            src = FLAG_INPUT.get(f["id"]) or {"p": "payment", "d": "infra", "i": "infra", "c": "words"}.get(f["id"][0], "words") if f["id"][1:2] == "_" else "words"
            add(src, "flag:" + f["id"], f["label"], .2 * f["weight"] * f["confidence"] / 100)
    # category patterns of the Rules page. Each different wording is one sign, repeated ones count less and less.
    sectors = {b["sector"] for b in c.brands}
    copied = {b["sector"] for a in (c.intel or {}).get("lookalikes", []) if a["kind"] == "brand" for b in c.k["brands"] if b["name"] == a["name"]}
    for ty in c.k["website_types"]:
        if ty["id"] in UNSCORED:
            continue
        for i, s in enumerate(ty["signals"]):
            if "flag" in s and s["flag"] in hits:
                src = FLAG_INPUT.get(s["flag"]) or ("payment" if s["flag"][0] == "p" else "words")
                add(src, "flag:" + s["flag"], c.names.get(s["flag"], s["flag"]))
                next(x for x in S[src] if x["k"] == "flag:" + s["flag"])["t"][ty["id"]] = round(.45 * s["w"], 3)
            elif "re" in s:
                text = c.where[s["in"]]
                if s["in"] == "url":  # only the name of the website, see TOPIC
                    if re.search(TOPIC.get(ty["id"], "(?!)"), names_in(c.site["host"])[0]):
                        continue
                    text = c.site["host"]
                found = list(dict.fromkeys(re.sub(r"\d+", "#", " ".join(m[0].lower().split()))[:50] for m in list(re.finditer(s["re"], text, re.I))[:60]))
                src = {"complaint": "story", "url": "url", "payment": "payment"}.get(s["in"], "words")
                for n, m in enumerate(found[:5]):
                    add(src, "%s:%s:%s" % (src, ty["id"], m), '"%s"' % m, 0, {ty["id"]: .5 * s["w"] * .6 ** n})
    # 1 complaint narrative
    if c.where["complaint"].strip():
        for s in read_words("narrative_model.json", c.where["complaint"], .9, "told", STORY_SHARE, 6):
            S["story"].append(s)
    else:
        note["story"] = "No narrative"
    # 2 address
    label, own = names_in(c.site["host"])
    for ty, rx in TOPIC.items():
        m = re.search(rx, label)
        if m and not c.trusted:
            add("url", "name:%s:%s" % (ty, m[0]), 'The name contains "%s"' % m[0], .1, {ty: 1.4})
    if re.search(r"(?:^|[.-])(?:gov|nic|govt)(?:[.-]|$)", c.site["host"]) and not re.search(r"\.(?:gov|nic)\.in$|\.gov$", c.site["host"]):
        add("url", "name:gov-imitation", "Imitates a .gov.in address", 1.4, {"fake_gov": 2.0})
    for sec in sorted(copied):
        add("url", "copies:" + sec, "The name imitates a brand (%s)" % sec, .3, SECTOR.get(sec))
    # 3 content: word model on the visible text and the text in pictures
    if len(page) > 60:
        S["content"] += read_words("type_model.json", page, 1.8, "word")
    if not S["content"]:
        note["content"] = "Page not readable" if not page.strip() else "Too little text in a language the model knows"
    # 4 brand shown on the page
    for sec in sorted(sectors):
        add("words", "shows:" + sec, "Presents itself as " + ", ".join(b["name"] for b in c.brands if b["sector"] == sec)[:80], .2, SECTOR.get(sec))
    if not page.strip():
        note.setdefault("words", "Page not readable")
    # 5 structure
    ph = c.phish
    if ph:
        if ph["result"] == "likely":
            add("structure", "phish:likely", "Built like known phishing pages", 0, {"phishing": 1.3})
    # 6 forms: brand on a foreign domain together with a request for secrets is phishing; each alone is not
    forms = (rec or {}).get("analysis", {}).get("forms", []) if rec else []
    asked = " | ".join(str(x).strip().split("\n")[0][:60] for f in forms for x in f["fields"]).lower()  # a label, not the paragraph beside it
    loose = " | ".join(" ".join(re.findall(r"""(?:name|id|placeholder|aria-label|type)\s*=\s*["']?([^"'>]{2,40})""", t)) for t in re.findall(r"(?is)<input\b[^>]*>", c.ev["html"])[:80] if not re.search(r"(?i)type\s*=\s*[\"']?(?:hidden|submit|search)", t)).lower()
    if not c.trusted:
        for rx, what, h, t in FIELDS:
            if re.search(rx, asked + " | " + loose):
                add("forms", "asks:" + what, "Asks for " + what, h, t)
        secret = any(s["k"].startswith("asks:") and s["h"] >= .3 for s in S["forms"])
        if secret and (c.brands or copied):
            # a known name on a foreign address that asks for secrets: that is what phishing means
            for src in ("url", "words"):
                for s in S[src]:
                    if s["k"].startswith(("copies:", "shows:")):
                        s["t"]["phishing"] = s["t"].get("phishing", 0) + (1.2 if copied else .4)
            add("forms", "brand+secret", "Asks for secrets while using the name of %s" % (c.brands[0]["name"] if c.brands else "another brand"), 1.6, {"phishing": 2.2 if copied else 1.1})  # named in the address too: no chance mention
    if rec and not S["forms"]:
        note["forms"] = "Nothing sensitive is asked" if forms or loose else "No input field"
    # 7 payment
    pay = c.pay or {}
    if pay.get("present"):
        kinds = {i["type"] for i in pay["ids"]}
        if "crypto_wallet" in kinds or any("rypto" in m for m in pay["modes"]):
            add("payment", "pays:crypto", "Takes cryptocurrency", .2, {"crypto": 1.3, "fake_invest": .3})
        if ("upi" in kinds or "bank_account" in kinds) and not pay["forms"]:
            add("payment", "pays:direct", "Shows a UPI ID or account instead of a checkout", .3, {"fraud_payment": .7})
        if any(g["known"] and not g["named_only"] and g["authorised"] for g in pay["gateways"]) and not hits & {"p_personal", "p_upi_mismatch"}:
            add("payment", "pays:gateway", "Uses a known, authorised payment gateway", -.6, {"fake_shop": .3})
    else:
        note["payment"] = "Not checked" if c.pay is None else "No payment information on the page"
    # 8 domain age: young is a weak sign, old lowers the suspicion a little (old websites do get hacked)
    if c.age is None:
        note["domain"] = "Registration date unknown"
    elif c.age >= 1825:
        add("domain", "age:old", "Registered %d years ago" % (c.age // 365), -.8)
    elif c.age >= 730:
        add("domain", "age:years", "Registered %d years ago" % (c.age // 365), -.4)
    elif not {"d_recent"} & hits:
        note["domain"] = "Registered %d days ago, no sign either way" % c.age
    # The registry itself blocks every change (transfer, update, delete). It is arranged by hand and paid for; throw-away domains do not have it.
    st = {re.sub(r"[^a-z]", "", str(x).lower()) for x in ((c.info or {}).get("registration") or {}).get("status", [])}
    if {"servertransferprohibited", "serverupdateprohibited", "serverdeleteprohibited"} <= st and (c.age or 0) >= 730 and "serverhold" not in st:
        add("domain", "locked", "Locked by the registry, as large companies do", -2.2)
    # Only checked institutions get such a name. Their websites are hacked at times, so it lowers the suspicion and does not end it.
    if INSTITUTION.search(c.site["host"]):
        add("domain", "institution", "A name that only checked institutions get", -1.2)
    # 9 infrastructure, 11 similarity, 12 history: only decisions made by people are passed on
    for o in near:
        if o.get("not"):  # an officer rejected this type: it counts against it here, and says nothing about harm
            q = 1 if o["same"] else max(o["text"], o["frame"] * .9)
            if q >= .45:
                add("history" if o["same"] else "similar", ("decided:" if o["same"] else "like:") + o["domain"], ("On this website" if o["same"] else "On the similar %s" % o["domain"]) + " an officer rejected: " + o["label"], 0, {o["not"]: -3 * q})
            continue
        good = o["type"] == "benign"
        t = {} if good or not o["type"] or o["type"] in UNSCORED else {o["type"]: 1}
        by = "an officer marked it genuine" if good else "an officer confirmed it as " + o["label"]
        if o["same"]:
            add("history", "decided:" + o["domain"], "This website was decided before: " + by, -3.2 if good else 2.6, {a: 3.4 for a in t})
            continue
        if max(o["text"], o["frame"]) >= .45:
            q = max(o["text"], o["frame"] * .9)
            add("similar", "like:" + o["domain"], "%d%% like %s (%s); %s" % (100 * max(o["text"], o["frame"]), o["domain"], "text" if o["text"] >= o["frame"] else "structure", by), (-1.8 if good else 2.0) * q, {a: 3 * q for a in t})
        if o["linked"] >= 40 and not good:
            add("infra", "joined:" + o["domain"], "Connected with %s (%d%%); %s" % (o["domain"], o["linked"], by), 1.5 * o["linked"] / 100, {a: 1.5 * o["linked"] / 100 for a in t})
    note.setdefault("similar", "No website decided by an officer is alike")
    note.setdefault("history", "Nothing recorded before")
    note.setdefault("infra", "Not compared" if c.rel is None else "No firm connection with a harmful website")
    # 10 lists: a category named by a list is one opinion; not being listed means nothing
    for x in (c.intel or {}).get("previous", []):
        if x.get("status") in ("blacklisted", "actioned", "reported") and x.get("category"):
            text = str(x["category"]).lower()
            for ty, rx in {**TOPIC, "phishing": "phish", "malware": "malware|trojan|apk", "gambling": "gambl|betting|casino", "fake_invest": "invest|trading", "fake_shop": "shop"}.items():
                if re.search(rx, text):
                    add("lists", "names:%s:%s" % (x.get("source"), ty), "%s names it: %s" % (x.get("source"), text[:60]), 0, {ty: 1.2})
    note.setdefault("lists", "Not checked" if c.intel is None else "Not on a list. This proves nothing." if c.intel["lists_checked"] else "No list is loaded")
    for k, x in (("url", "Nothing unusual"), ("words", "No telling words"), ("structure", "Not like known phishing pages" if ph and ph["result"] == "unlikely" else "Unclear" if ph else "Page not readable"), ("payment", "Nothing unusual"), ("story", "No telling words"), ("domain", "")):
        note.setdefault(k, x)
    return S, note


# ---- adding up ----

def soft(x, most):
    """A ceiling that is approached, not hit: the tenth sign of one input hardly adds anything."""
    return most * math.tanh(x / most)


def points(s, state):
    """Points of one sign after what officers taught."""
    d = (state or {}).get("signs", {}).get(s["k"]) if s["k"] else None
    if not d:
        return s["h"], s["t"]
    t = {**s["t"]}
    for ty, x in d["t"].items():
        t[ty] = t.get(ty, 0) + x
    return s["h"] + d["h"], t


def score(signs, state=None):
    """signs: {input: [sign]} -> probabilities and the share of every input."""
    H, S, parts = 0, {}, {}
    trust = (state or {}).get("trust", {})
    for src, (_, mt, mh) in INPUTS.items():
        got = signs.get(src) or []
        h, t = 0, {}
        for s in got:
            a, b = points(s, state)
            h += a
            for ty, x in b.items():
                t[ty] = t.get(ty, 0) + x
            for x in b.values():  # one sign that an administrator made very strong may pass the ceiling
                mt = x if x > max(mt, 5) else mt
        w = trust.get(src, 1)
        h, t = (state or {}).get("trust_harm", {}).get(src, 1) * soft(h, mh), {ty: w * soft(x, mt) for ty, x in t.items()}
        H += h
        for ty, x in t.items():
            S[ty] = S.get(ty, 0) + x
        parts[src] = {"h": h, "t": t}
    H = START + 5 * math.tanh(H / 6)  # inputs overlap too: no pile of signs makes the engine certain
    # broad types step back when a more exact one has real support
    exact = max((x for ty, x in S.items() if ty not in BROAD), default=0)
    if exact >= 1.2:
        S = {ty: x - .5 * min(exact - 1.2, 2) if ty in BROAD else x for ty, x in S.items()}
    return {"harm": 1 / (1 + math.exp(-max(-30, min(30, H)))), "H": H, "S": S, "parts": parts}


def types_of(S, ids):
    e = {ty: math.exp(SHARP * max(-3, S.get(ty, 0))) for ty in ids}
    n = sum(e.values())
    return {ty: x / n for ty, x in e.items()}


def decide(r, ids, readable, strong=False):
    """(type, confidence, order of types). Benign needs a page that was read and no firm evidence against it."""
    p = types_of(r["S"], ids)
    order = sorted(ids, key=lambda ty: (-p[ty], ty))
    if r["harm"] < LIMITS["benign"] and readable and not strong:
        return "benign", min(1 - r["harm"], .8), order, p
    if r["S"].get(order[0], 0) < LIMITS["least"] or p[order[0]] < LIMITS["type"] or r["harm"] < LIMITS["harm"]:
        return "undetermined", r["harm"], order, p
    return order[0], r["harm"] * p[order[0]], order, p


def explain(signs, note, r, state, ty):
    """The twelve inputs for the page: what each one says for the chosen type and for harmful."""
    out = []
    for src, (name, mt, mh) in INPUTS.items():
        got, q = [], r["parts"][src]
        for s in signs[src]:
            h, t = points(s, state)
            a = t.get(ty, 0)
            best = max(t, key=t.get) if t and max(t.values()) >= .15 else None
            taught = bool(s["k"]) and s["k"] in (state or {}).get("signs", {})
            if abs(h) >= .05 or abs(a) >= .1 or best and best != ty:
                got.append({"say": s["say"], "h": round(h, 2), "type": round(a, 2), "other": best if best != ty else None, "learned": taught})
        got.sort(key=lambda x: -abs(x["type"]) - abs(x["h"]))
        top = max(q["t"], key=q["t"].get) if q["t"] and max(q["t"].values()) >= .3 else None
        out.append({"id": src, "name": name, "harm": round(q["h"], 2), "type": round(q["t"].get(ty, 0), 2), "speaks_for": top, "trust": round(100 * (state or {}).get("trust", {}).get(src, 1)), "trust_harm": round(100 * (state or {}).get("trust_harm", {}).get(src, 1)), "signs": got[:12], "note": None if got else note.get(src) or "No sign either way"})
    return out
