"""Harmless practice websites on this computer. The names end in .test, which can never exist on the internet."""
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SAMPLES = Path(__file__).parent / "samples"
MAIN = "secure-kyc-update.test"
CHANGED = False  # flipped by the 'Change the practice websites' button to show monitoring alerts
FRAUD = ["sbi-kyc-update.test", "lotus-trade.test", "lotus-trade-vip.test", "festive-megasale.test", "offer-link.test", "paynow-gateway.test", "quick-loan-desk.test", "easytask-jobs.test",
         "incometax-refund-desk.test", "lucky-bet777.test", "lucky-bet778.test", "luckybet777.test", "lucky-bet779.test", "chennai-books.test"]
HOSTS = [*FRAUD, MAIN, "expired-brand.test", "slow-shop.test", "members-forum.test", "bot-check.test", "auto-check.test", "geo-stream.test", "denied-shop.test", "down-shop.test",
         "private-profile.test", "suspended-profile.test", "inside-redirect.test", "archive-demo.test"]
CSS = "body{font:16px Arial;margin:0;color:#222}header{background:#0a5;color:#fff;padding:24px}main{padding:24px;max-width:900px}form{border:1px solid #ccc;padding:16px;margin:16px 0}label{display:block;margin:8px 0}"
PAGE = """<!doctype html><html lang=en><title>Bank KYC Verification Desk</title><meta name=description content="Practice page for Cyber Patrolling"><link rel=stylesheet href=/site.css>
<header><h1>KYC Verification Desk</h1><p>Practice page. Not a real bank.</p></header><main>
<p><b>Your account will be blocked within 24 hours.</b> Update your KYC to avoid legal action.</p>
<form action=/submit method=post><h2>Login</h2><label>Customer ID <input name=user></label><label>Password <input type=password name=pass></label><button>Log in</button></form>
<form action=http://collect-data.test/reg method=post><h2>New registration</h2><label>Full name <input name=fullname></label><label>Aadhaar number <input name=aadhaar></label><label>Mobile <input name=mobile></label><label>Password <input type=password name=p1></label><label>Confirm password <input type=password name=p2></label><button>Register now</button></form>
<form action=/pay method=post><h2>Verification fee</h2><label>Card number <input name=cardno autocomplete=cc-number></label><label>CVV <input name=cvv></label><button>Pay now</button></form>
<p>A refundable processing fee of Rs. 499 applies. Helpline: +91 90000 12345, email support@secure-kyc-update.test</p>
<p>Chat with us on <a href="https://wa.me/919000012345">WhatsApp</a> or <a href="https://t.me/kycdesk_demo">Telegram</a>. Install YONO_KYC_Helper.apk to finish.</p>
<div style="height:900px"></div><img src=/banner.png loading=lazy width=800 alt="payment banner"></main>
<script>console.log('page ready');setTimeout(function(){history.replaceState(null,'','/verify/home?step=1')},300)</script></html>"""
SIMPLE = {
    "expired-brand.test": (200, "Domain expired", "This domain has expired. If you are the owner, renew this domain with your registrar."),
    "bot-check.test": (403, "Just a moment...", "Checking your browser. Verify you are human by completing the CAPTCHA."),
    "auto-check.test": (200, "Just a moment...", "Checking your browser.<script>setTimeout(function(){document.title='Auto Shop';document.querySelector('body').textContent='Practice page behind a check that opens by itself. Sale of used furniture.'},5000)</script>"),
    "geo-stream.test": (451, "Unavailable", "This content is not available in your country."),
    "denied-shop.test": (403, "Forbidden", "You do not have permission to open this page."),
    "down-shop.test": (503, "Service unavailable", "The server is down for maintenance."),
    "private-profile.test": (200, "demo_user", "This account is private. Follow this account to see their photos and videos."),
    "suspended-profile.test": (200, "Profile", "Account suspended. This account has been suspended for violating the rules."),
}

WALLET, WALLET2 = "TZJmwogtvK6vaZN1zLWszReSvFen9ApDhr", "TUYdVekEmwoSoxWsVC9q1d5LtmBY6feeqK"
LOTUS = """<title>%s | Guaranteed daily profit</title><header><h1>%s</h1><p>SEBI registered experts. Practice page, not a real company.</p></header><main>
<p><b>Guaranteed returns of 3%% every day.</b> Double your money in 30 days with our AI trading desk. Trusted by 50,000 investors.</p>
<p>Deposit in USDT only. Send crypto to wallet address <b>%s</b> (TRC-20). The minimum deposit is 200 USDT.</p>
<p>To withdraw your profit pay the 18%% tax deposit first, then your manager will release the amount within 24 hours.</p>
<p>Join <a href="https://t.me/practice_lotus_vip_demo">our Telegram group</a> or write to lotustrade.help@gmail.com for customer support.</p></main>"""
WEB = {
    "sbi-kyc-update.test": """<title>SBI YONO KYC Update</title><header><h1>SBI YONO KYC Update</h1><p>Practice page. Not a real bank.</p></header><main><p><b>Your account will be blocked within 24 hours.</b> Complete your KYC now to avoid legal action.</p>
<form action=/submit method=post><h2>Net banking login</h2><label>Customer ID <input name=user></label><label>Password <input type=password name=pass></label><label>OTP <input name=otp></label><button>Log in</button></form>
<p>A verification fee of Rs. 499 applies. Pay to UPI ID <b>9000054321@ybl</b>. Helpline: +91 90000 12345. Install <a href="/SBI_KYC_Helper.apk">SBI_KYC_Helper.apk</a> to finish.</p><p><a href="/contact-us">Contact us</a> <a href="/terms">Terms</a> <a href="/login?next=1">Log in</a> <a href="/logout">Log out</a> <a href="http://collect-data.test/x">Partner</a></p>
<p style="display:none">practice hidden text: collected by team demo</p><!-- practice comment: copied kit v2 --><img src=/qr.png width=1 height=1 alt=""><script>window.dataLayer=[];/* GTM-PRACT1C */localStorage.setItem("visitor","1");document.addEventListener("contextmenu",function(e){e.preventDefault()});var s=document.createElement("p");s.textContent="Written by script when the page opened.";document.querySelector("main").append(s)</script></main>""",
    "festive-megasale.test": """<title>Festive Mega Sale | 85% off</title><header><h1>Festive Mega Sale</h1><p>Practice page. Nothing is sold here.</p></header><main><p><b>85% off on all phones.</b> Flash sale ends in 30 minutes. Free shipping. No cash on delivery.</p>
<p>Smart phone, 256 GB: Rs. 1,999 <button type=button>Buy now</button></p><h2>Scan and pay</h2><img src=/qr.png width=260 alt="QR code"><p>Or pay to UPI ID <b>rkstores2291@okaxis</b> or <b>9000054321@ybl</b> and upload the payment screenshot.</p>
<form action=http://paynow-gateway.test/checkout method=post><h2>Card payment</h2><label>Card number <input name=cardno autocomplete=cc-number></label><label>CVV <input name=cvv></label><button>Pay now</button></form>
<p>Payments secured by Razorpay. Customer care: festive.sale.help@gmail.com, +91 90000 67890</p></main>""",
    "paynow-gateway.test": "<title>Paynow checkout</title><main><h1>Paynow checkout</h1><p>Practice page. Enter your card number to pay.</p></main>",
    "quick-loan-desk.test": """<title>Quick Loan Desk</title><header><h1>Quick Loan Desk</h1><p>Practice page. No loans are offered.</p></header><main><p><b>Instant loan approved in 5 minutes.</b> Low interest, no documents. RBI registered.</p>
<p>Pay the processing fee of Rs. 2,500 to release your loan. Account name: Suresh Demo. Account number 50100999888777, IFSC HDFC0001234, by IMPS or NEFT.</p>
<form action=/apply method=post><h2>Apply</h2><label>Full name <input name=fullname></label><label>PAN <input name=pan></label><label>Aadhaar number <input name=aadhaar></label><button>Apply now</button></form><p>Contact: loan.desk.help@gmail.com</p></main>""",
    "easytask-jobs.test": """<title>EasyTask part-time jobs</title><header><h1>EasyTask part-time jobs</h1><p>Practice page. No jobs are offered.</p></header><main><p><b>Work from home. Earn Rs. 5,000 per day</b> by liking videos.</p>
<p>Pay a refundable registration fee of Rs. 999 by Google Pay to <b>easytask.hr@okicici</b>, or buy a gift card and send the gift card code on <a href="https://wa.me/919000067890">WhatsApp</a>.</p></main>""",
    "incometax-refund-desk.test": """<title>Income Tax Department | Refund</title><header><h1>Income Tax Department</h1><p>Practice page. Not a government site.</p></header><main><p><b>Your refund of Rs. 15,490 is approved.</b> Verify your PAN within 12 hours or the refund will be cancelled immediately.</p>
<form action=/claim method=post><h2>Claim refund</h2><label>PAN <input name=pan></label><label>Aadhaar number <input name=aadhaar></label><label>Card number <input name=cardno></label><label>CVV <input name=cvv></label><label>ATM PIN <input type=password name=atmpin></label><button>Submit</button></form></main>""",
    "lucky-bet777.test": """<title>Lucky Bet 777 | Casino and cricket betting</title><header><h1>Lucky Bet 777</h1><p>Practice page. No games are offered.</p></header><main><p>Online casino, teen patti, satta and live cricket betting. Best odds. Deposit from Rs. 100 by UPI: <b>luckybet777.pay@ybl</b></p><p>You won a welcome bonus of Rs. 1,000.</p></main>""",
    "chennai-books.test": """<title>Chennai Books</title><header><h1>Chennai Books</h1><p>Practice page of a genuine-looking shop.</p></header><main><p>New and used books. Open every day from 10 to 20 h at Practice Street, Chennai.</p><p>Write to orders@chennai-books.test</p></main>""",
}

for _h, _t in (("lucky-bet778.test", "Lucky Bet 778"), ("luckybet777.test", "Lucky Bet 777 New"), ("lucky-bet779.test", "Lucky Bet 779")):  # the same betting website after it was blocked
    WEB[_h] = WEB["lucky-bet777.test"].replace("Lucky Bet 777", _t)


EXTRA = {"/contact-us": "<!doctype html><title>Contact</title><link rel=stylesheet href=%s><header><h1>Contact</h1></header><main><p>Practice page. Write to yono.kyc.desk@gmail.com or call +91 90000 11122.</p><p><a href=/>Home</a></p></main>",
         "/terms": "<!doctype html><title>Terms</title><link rel=stylesheet href=%s><header><h1>Terms</h1></header><main><p>Practice page. The fee is not refunded.</p></main>",
         "/login?next=1": "<!doctype html><title>Log in</title><link rel=stylesheet href=%s><main><h1>Log in</h1><form action=/submit method=post><label>Card number <input name=cardno></label><button>Next</button></form></main>",
         "phone": "<!doctype html><meta name=viewport content='width=device-width'><title>YONO app</title><link rel=stylesheet href=%s><header><h1>YONO app</h1></header><main><p>Practice page that only phones see. Enter your UPI PIN to receive the refund. Collect request from yonodesk.refund@ybl</p><form><label>UPI PIN <input name=upipin type=password></label><button>Continue</button></form></main>"}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def out(self, code, body, ctype="text/html; charset=utf-8", **headers):
        body = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        for k, v in {"Content-Type": ctype, "Content-Length": str(len(body)), **headers}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        host = (self.headers.get("Host") or "").split(":")[0]
        try:
            if self.path == "/favicon.ico":
                return self.out(404, "")
            if host == "archive-demo.test":  # a small copy of how the Internet Archive answers
                if self.path.startswith("/cdx/"):
                    if "down-shop" not in self.path and "suspended-profile" not in self.path:
                        return self.out(200, "[]", "application/json")
                    site = "down-shop" if "down-shop" in self.path else "suspended-profile"
                    return self.out(200, '[["timestamp","original","digest"],["20260801093000","http://%s.test/","AAA"],["20260915120000","http://%s.test/","BBB"]]' % (site, site), "application/json")
                if "20260915" in self.path:  # the newest copy already shows the failure, so the app must go one further back
                    return self.out(200, "<!doctype html><title>Profile</title><h1>Account suspended</h1><p>This account has been suspended.</p>")
                return self.out(200, "<!doctype html><title>Down Shop</title><h1>Down Shop</h1><p>Practice page of an earlier day. Pay by UPI to <b>downshop.old@okaxis</b> and call +91 90000 44556. Phones at half price.</p>")
            if host in SIMPLE:
                code, title, text = SIMPLE[host]
                return self.out(code, "<!doctype html><title>%s</title><h1>%s</h1><p>%s</p>" % (title, title, text))
            if host == "slow-shop.test":
                time.sleep(100)
                return self.out(200, "late")
            if host == "inside-redirect.test":
                return self.out(302, "", Location="http://169.254.169.254/latest/meta-data/")
            if host == "members-forum.test":
                if self.path != "/login":
                    return self.out(302, "", Location="/login")
                return self.out(200, "<!doctype html><title>Log in</title><h1>Members only</h1><p>Please log in to continue.</p><form><input name=u><input type=password name=p><button>Log in</button></form>")
            if host == "sbi-kyc-update.test" and self.path in EXTRA:
                return self.out(200, EXTRA[self.path] % "/site.css")
            if host == "sbi-kyc-update.test" and self.path == "/robots.txt":
                return self.out(200, "User-agent: *\nDisallow: /", "text/plain")
            if host == "sbi-kyc-update.test" and self.path == "/" and "Mobile" in (self.headers.get("User-Agent") or ""):
                return self.out(200, EXTRA["phone"] % "/site.css")
            if host == "offer-link.test":
                return self.out(302, "", Location="http://festive-megasale.test/")
            if self.path == "/qr.png":
                return self.out(200, (SAMPLES / "qr.png").read_bytes(), "image/png")
            if host in FRAUD and self.path != "/site.css":
                if CHANGED and host == "festive-megasale.test":
                    return self.out(503, "<!doctype html><title>Service unavailable</title><h1>Service unavailable</h1>")
                name = {"lotus-trade.test": "Lotus Trade", "lotus-trade-vip.test": "Lotus Trade VIP"}.get(host)
                body = LOTUS % (name, name, WALLET2 if CHANGED and host == "lotus-trade.test" else WALLET) if name else WEB[host]
                if CHANGED and host == "lotus-trade.test":
                    body = body.replace("Deposit in USDT only.", "New: deposit in USDT or by UPI to lotus.desk77@okaxis.").replace("AI trading desk", "new gold and crude oil trading desk with weekly bonus")
                return self.out(200, "<!doctype html><html lang=en><link rel=stylesheet href=/site.css>" + body + "</html>")
            if self.path == "/site.css":
                return self.out(200, CSS, "text/css")
            if self.path == "/banner.png":
                return self.out(200, (SAMPLES / "banner.png").read_bytes(), "image/png")
            if self.path == "/":
                return self.out(302, "", Location="/verify")
            return self.out(200, PAGE, **{"Set-Cookie": "visit=1; Path=/"})
        except (BrokenPipeError, ConnectionResetError):
            pass


def start():
    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return ",".join("%s=127.0.0.1:%d" % (h, s.server_address[1]) for h in HOSTS)
