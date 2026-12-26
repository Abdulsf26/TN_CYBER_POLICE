"""Quick check of the classification engine and of learning, without browser or network (a few seconds).

    python tests/check_types.py
The pages are written for this test: they show that every type can be reached, not how often the engine is right.
Measured accuracy: NOTES.txt, chapter 5.
"""
import json
import os
import shutil
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["PATROL_DATA"] = tmp = tempfile.mkdtemp()
from app import engine, knowledge, learning, store  # noqa: E402

BAD, N = [], 0


def ok(what, good, seen=""):
    global N
    N += 1
    print("PASS " if good else "FAIL ", what, "" if good else "  <- %s" % (seen,))
    if not good:
        BAD.append(what)


K = knowledge.get()
IDS = [t["id"] for t in K["website_types"] if t["id"] not in engine.UNSCORED]
FLAG = {f["id"]: f for f in K["flags"]}


def site(host, page="", story="", fields=(), brands=(), flags=(), copied=(), near=(), pay=None, age=None, trusted=None):
    c = types.SimpleNamespace(k=K, info=None, site={"host": host, "url": "http://" + host}, ev={"rec": {"analysis": {"forms": [{"fields": list(fields)}] if fields else []}}, "html": ""}, where={"page": page, "complaint": story, "url": host, "payment": "", "any": page + story + host},
                              brands=[b for b in K["brands"] if b["name"] in brands], intel={"lookalikes": [{"kind": "brand", "name": n} for n in copied], "previous": [], "lists_checked": []}, pay=pay, rel=None, phish=None, age=age, trusted=trusted, names={i: f["label"] for i, f in FLAG.items()})
    hits = [{"id": i, "label": FLAG[i]["label"], "weight": FLAG[i]["weight"], "confidence": 80, "state": "hit"} for i in flags]
    return engine.collect(c, set(flags), hits, list(near))[0]


def judge(signs, state=None, firm=False):
    r = engine.score(signs, state)
    ty, conf, order, p = engine.decide(r, IDS, True, firm)
    return ty, round(conf, 2), round(r["harm"], 2), order[0]


B = {s: next(b["name"] for b in K["brands"] if b["sector"] == s) for s in ("bank", "government", "social", "service")}
RISK = ("d_recent", "c_offers", "p_personal", "i_complaints")
CASES = {
    "phishing": site("sbi-verify-login.test", "Verify your account. Update your KYC", "I entered my OTP and password in the link in SMS", ["User ID", "Password", "OTP"], [B["bank"]], ("c_login", "c_sensitive", "d_recent", "d_lookalike"), [B["bank"]]),
    "fake": site("brand-deals-official.test", "Welcome to the official page", "It is a fake website, a fake site", flags=("c_brand", "d_recent", "i_complaints", "c_claims")),
    "impersonation": site("company-help-desk.test", "Official notice of the company", "He was posing as an officer and claimed to be from the head office", flags=("c_fake_identity", "c_brand", "d_recent", "i_complaints")),
    "fake_gov": site("pm-yojana-gov.test", "Ministry of Finance, Government of India. Apply for subsidy under PM Yojana", "Fake government yojana website took my fee", ["Aadhaar number"], [B["government"]], ("c_fake_identity", "d_recent", "p_personal")),
    "fake_bank": site("netbanking-kyc.test", "Net banking. Your account will be blocked, complete KYC with your debit card", "bank account blocked message, KYC", ["Customer ID"], [B["bank"]], ("c_fake_identity", "d_recent", "c_urgent")),
    "fake_invest": site("wealth-trade-pro.test", "Guaranteed returns 5% daily profit. IPO allotment and stock tips, trading account", "Invested in trading app, cannot withdraw my profit", flags=RISK),
    "fake_loan": site("instant-loan-now.test", "Instant loan approved in 5 minutes. Low interest. Pay processing fee", "Paid processing fee for loan, never got the loan", ["Loan amount", "PAN card"], flags=RISK),
    "fake_job": site("hr-recruit-online.test", "Part time job, work from home. Earn 3000 per day. Registration fee", "Got a job offer on telegram, task work, paid fee", ["Upload resume"], flags=RISK),
    "fake_shop": site("mega-sale-store.test", "Flash sale 90% off. Add to cart. Buy now. Cash on delivery not available", "Ordered a phone, not delivered", flags=RISK),
    "fake_support": site("refund-helpline.test", "Customer care helpline 24x7. Refund support", "Found the customer care number on google for a refund", flags=("c_support", "d_recent", "i_complaints", "c_claims")),
    "fake_service": site("bharat-parcel-gas.test", "Your parcel is on hold. Electricity bill due, gas connection, courier fee", "Courier parcel message, electricity bill", brands=[B["service"]], flags=RISK),
    "fake_social": site("instagram-badge.test", "Log in with Instagram to get your blue badge", "My Instagram account was hacked", ["Username", "Password"], [B["social"]], ("c_brand", "d_recent", "c_sensitive")),
    "malware": site("app-download-update.test", "Install the app: update.apk. Allow unknown sources. Use AnyDesk", "Asked me to install an apk and screen share", flags=("c_malware", "d_recent", "i_complaints")),
    "landing": site("lucky-winner-gift.test", "Congratulations, you have won! Claim your prize. Spin the wheel, lucky draw", "Lottery prize message, gift", flags=RISK),
    "gambling": site("satta-king-bet.test", "Casino, satta, matka, rummy, teen patti, roulette. Place a bet", "Lost money in betting", flags=("d_recent", "p_personal", "i_complaints")),
    "illegal": site("hidden-videos.test", "Leaked video, adult videos xxx, escort service", "Obscene and nude morphed photos of me", flags=("d_recent", "d_privacy", "i_complaints", "c_claims")),
    "fraud_payment": site("pay-upi-collect.test", "Scan to pay. Pay using UPI. Upload payment screenshot", "I scanned the QR code from the payment link", ["UTR number"], flags=("p_qr", "p_personal", "p_link", "p_embedded", "d_recent")),
    "crypto": site("coin-stake-usdt.test", "Bitcoin and USDT staking, mining, airdrop. Send to wallet address TRC20", "Lost USDT on Binance to a crypto site", ["Wallet address"], flags=("p_crypto", "d_recent", "c_offers", "i_complaints"))}
wrong = {k: judge(s) for k, s in CASES.items() if judge(s)[0] != k}
ok("Each of the 18 harmful types is found on a typical page", not wrong, wrong)
quiet = site("ravi-tailors.test", "Ravi Tailors. Shirts and suits made to measure in Madurai. Open Monday to Saturday", age=3000)
ok("A quiet old business is called benign, with limited confidence", judge(quiet)[0] == "benign" and judge(quiet)[1] <= .8, judge(quiet))
ok("Harmful without a clear type gives 'category undetermined'", judge(site("abc.test", "Hello", flags=("d_recent", "p_personal", "p_multiple", "d_blacklist", "i_reports")), firm=True)[0] == "undetermined")
ok("A shop with ordinary sales language is not called harmful for its words alone", judge(site("books-shop.test", "Add to cart. Buy now. Free shipping. Flash sale", age=2500))[2] < .6, judge(site("books-shop.test", "Add to cart. Buy now. Free shipping. Flash sale", age=2500)))
many = site("x.test", "casino betting satta matka rummy roulette slots jackpot odds " * 5)
ok("Many words of one kind stay below the ceiling of their input", 0 < engine.score(many)["parts"]["words"]["t"]["gambling"] <= 3, engine.score(many)["parts"]["words"])
kit = "<html><body>" + "<div><form><p>%s</p><input name=a><input name=b><button>x</button></form><ul><li>q</li></ul></div>" * 6 + "</body></html>"
a, b, d = engine.skeleton(kit % (("one",) * 6)), engine.skeleton((kit % (("two",) * 6)).replace("<p>two", "<p style='color:red'>other words")), engine.skeleton("<html><body>" + "<table><tr><td><a>x</a></td><td><img></td></tr></table><h2>y</h2>" * 9 + "</body></html>")
ok("The frame of a kit is recognised when only the words change", a and a == b and len(set(a) & set(d)) < len(a) / 5)

# ---- learning ----
store.init()


def teach(host, ty, decision=None, said=None, **q):
    s = site(host, **q)
    sid = store.run("INSERT INTO sites(case_id,url,host,domain,profile,fingerprint) VALUES('t',?,?,?,'{}','x')", "http://" + host, host, host)
    p = {"classification": {"type": said or judge(s, learning.active())[0], "signs": s}, "flags": [{"id": f, "state": "hit"} for f in q.get("flags", ())], "keys": {"pay": [q["upi"]] if "upi" in q else []}}
    return learning.record({"id": sid, "domain": host, "url": "http://" + host}, p, sid, decision or ("benign" if ty == "benign" else "modify"), ty, {})


STORE = dict(page="Flash sale 80% off. Add to cart. Buy now", flags=("c_offers", "d_recent", "p_upi_mismatch"))
first = judge(site("new-one.test", **STORE))
r = teach("honest-one.test", "benign", **STORE)
ok("Marked genuine: exactly the signs that led to 'harmful' lose points", r["used"] and r["changed"] and all(x["change"] < 0 and x["for"] == "Harmful" for x in r["changed"]), r)
one = judge(site("new-one.test", **STORE), learning.active())
ok("One correction moves a similar website only a little", first[2] - .2 <= one[2] < first[2], (first, one))
for n in range(6):
    teach("honest-%d.test" % n, "benign", **STORE)
six = judge(site("new-one.test", **STORE), learning.active())
ok("Seven corrections from separate websites do turn the result", first[2] >= .6 > six[2], (first, six))
ok("Other fraud is still found", judge(CASES["gambling"], learning.active())[0] == "gambling" and judge(CASES["phishing"], learning.active())[0] == "phishing")
black = site("listed.test", flags=("d_blacklist",))
x, y = (engine.score(black, s)["parts"]["lists"]["h"] for s in (None, learning.active()))
ok("A blacklist entry keeps most of its weight", y > .7 * x, (x, y))
for l in store.rows("SELECT id FROM lessons"):
    learning.switch(l["id"], False)
ok("Lessons that are switched off leave nothing behind", judge(site("new-one.test", **STORE)) == first and not learning.active())
store.run("DELETE FROM lessons")
P = dict(page="Trading account with daily profit. Invest now", flags=RISK)
b4 = judge(site("p-new.test", **P))
for n in range(4):
    teach("p%d.test" % n, "crypto", **P)
ok("A corrected type wins on similar pages later", b4[3] == "fake_invest" and judge(site("p-new.test", **P), learning.active())[3] == "crypto", (b4, judge(site("p-new.test", **P), learning.active())))
store.run("DELETE FROM lessons")
J = dict(page="Flash sale 80% off designer watches bracelets necklaces earrings. Add to cart. Buy now", flags=("c_offers", "p_upi_mismatch"))
b4 = judge(site("w.test", **J))
teach("w0.test", None, "reject", b4[3], **J)
af = judge(site("w.test", **J), learning.active())
ok("A rejected type loses points and nothing is learned about harm", engine.score(site("w.test", **J), learning.active())["S"][b4[3]] < engine.score(site("w.test", **J))["S"][b4[3]] and abs(af[2] - b4[2]) < .001, (b4, af))
w = learning.words_of(J["page"])
m = learning.recall(w, [(w, None, True, 1, "fake_shop")])
ok("Pages with the same words are told which type was wrong", len(m) == 1 and m[0]["h"] == 0 and m[0]["t"]["fake_shop"] < -1, m)
S = site("g.test", **STORE)
store.run("DELETE FROM lessons")
one_gang = [{"signs": S, "right": None, "harmful": 0, "said": "fake_shop", "decision": "benign", "weight": 1 / (1 + n), "flags": {"hit": [], "marks": {}}, "groups": ["pay:one"]} for n in range(7)]
apart = [{**l, "weight": 1} for l in one_gang]
ok("Seven websites of one operator teach less than seven separate ones", engine.score(S, learning.teach(one_gang, learning.USUAL))["H"] > engine.score(S, learning.teach(apart, learning.USUAL))["H"])
c = learning.check([{**l, "groups": ["d%d" % n]} for n, l in enumerate(apart)] * 2, learning.USUAL)
ok("The learned state is tested on decisions it has not seen", c and c["n"] == 14 and c["after"] >= c["before"], c)
shutil.rmtree(tmp, ignore_errors=True)
# Genuine pages must not be marked for a word. rourab.com, the page of a professor of cryptography, was: "crypto" in "cryptography" was read as a payment.
from app import profile, rules  # noqa: E402
NAMED = lambda text: [m["name"] for m in K["payment_modes"] if __import__("re").search(m["re"], text, 2)]  # noqa: E731
ok("Cryptography is not cryptocurrency", not NAMED("Research on Cryptography and related VLSI design, cryptographic hardware, cryptanalysis") and NAMED("Pay in crypto") and NAMED("USDT TRC20"))
ok("An old website that writes about bitcoin does not take it", not profile.coin_use("Bitcoin fell 3% as traders sell. Investors who pay attention to crypto trading", True))
ok("A request for cryptocurrency counts on every website", all(profile.coin_use(x, True) for x in ("Deposit in USDT only", "Send 0.1 BTC to this address: pay with bitcoin", "Minimum deposit is 200 USDT")))
ok("A young website that deals in cryptocurrency counts", profile.coin_use("BTC/USDT 104090. Register now and start trading", False) and not profile.coin_use("My lectures on cryptography", False))
ok("Selling gift cards is not asking to be paid with them", not profile.CARD_ASKED.search("Buy gift cards for Diwali. Pay using UPI or card") and profile.CARD_ASKED.search("Pay the registration fee with a Google Play gift card") and profile.CARD_ASKED.search("send the gift card code on WhatsApp"))
phones = lambda x: [e["value"] for e in rules.extract(x, None)[0] if e["type"] == "phone"]  # noqa: E731
ok("Page numbers of a journal are not a phone number", not phones("IEEE Access, Vol: 12, pp 68814-68827, 2024") and not phones("ISBN 9788126543210") and phones("Call 98765-43210") and phones("P: 9876543210"))
from app.workers.capture import CLAIMS  # noqa: E402
prize = next(rx for n, rx in CLAIMS if n.startswith("Prize"))
import re  # noqa: E402
ok("\"You won't\" is not a prize", not re.search(prize, "Otherwise you won't have any uptake, you won’t", re.I) and re.search(prize, "Congratulations, you won Rs 5 lakh", re.I))
q = judge(site("dept.example.ac.in", "Department of Computer Science. Research on cryptography, publications, students", age=4000))
ok("The page of a university department is genuine", q[0] == "benign", q)

def unread(points, hits, flags=("p_multiple",), age=None):  # a page that refused the app, with a story of fraud
    c = types.SimpleNamespace(k=K, ev={"rec": None, "html": ""}, where={"page": "", "complaint": "", "url": "", "payment": "", "any": ""}, site={"host": "refused.test"}, brands=[], points=points, age=None, trusted=None, intel=None, rel=None)
    told = site("refused.test", story="It is a fake website, he was posing as an officer. I was cheated and lost my money, they threatened me", flags=flags, age=age)
    keep = profile.decided, engine.collect
    profile.decided, engine.collect = lambda *a: [], lambda *a: (told, {})
    try:
        return profile.classify(c, hits, [], {"sketch": [], "frame": [], "words": []})
    finally:
        profile.decided, engine.collect = keep


low, high, listed = unread(14, {"p_multiple"}), unread(45, {"p_multiple"}, RISK), unread(14, {"d_blacklist"})
ok("Low risk and an unread page: not judged, instead of suspicious", low["type_label"].startswith("Not judged") and "could not be read" in low["why"][0], low["type_label"])
shared = unread(14, {"i_payment"}, ("i_payment",), 8000)
ok("The same when only a payment identifier was seen elsewhere", shared["type_label"].startswith("Not judged"), shared["type_label"])
ok("Many points or a blacklist entry stay suspicious without the page", not high["type_label"].startswith("Not judged") and not listed["type_label"].startswith("Not judged"), (high["type_label"], listed["type_label"]))

print("\n%d of %d checks passed" % (N - len(BAD), N))
sys.exit(bool(BAD))
