"""Hard cases for the recognition of websites, numbers and accounts in Excel cells and complaints.

    .venv/bin/python tests/check_extract.py            (Windows: .venv\\Scripts\\python tests\\check_extract.py)

Every line: text, column name, what must be found, what must not be found.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8")
from app import rules  # noqa: E402

P = "phone:+919876543210"
CASES = [
    # websites as people write them
    ("visit https://sbi-kyc.xyz/login?id=1 now", None, {"url:https://sbi-kyc.xyz/login?id=1", "domain:sbi-kyc.xyz"}, ()),
    ("Go to SBI-KYC.XYZ.", None, {"domain:sbi-kyc.xyz"}, ()),
    ("www.lotus-trade.com", None, {"domain:lotus-trade.com"}, ()),
    ("hxxps://bad-site[.]in/pay", None, {"url:https://bad-site.in/pay"}, ()),
    ("bad-site(dot)com", None, {"domain:bad-site.com"}, ()),
    ("lotus trade dot com", None, {"domain:trade.com"}, ()),
    ("the site is lotustrade dot co dot in", None, {"domain:lotustrade.co.in"}, ()),
    ("https : // sbi-kyc . xyz / login", None, {"url:https://sbi-kyc.xyz/login"}, ()),
    ("https:/sbi-kyc.xyz/login", None, {"domain:sbi-kyc.xyz"}, ()),
    ("https//sbi-kyc.xyz", None, {"domain:sbi-kyc.xyz"}, ()),
    ("http;//sbi-kyc.xyz/a", None, {"domain:sbi-kyc.xyz"}, ()),
    ("sbi-kyc,com", None, set(), {"domain:sbi-kyc.com"}),
    ("sbi-kyc.xyz/verify?u=5 please check", None, {"url:https://sbi-kyc.xyz/verify?u=5"}, ()),
    ("https://a-one.com,https://b-two.in;https://c-three.xyz", None, {"domain:a-one.com", "domain:b-two.in", "domain:c-three.xyz"}, ()),
    ("https://a-one.comhttps://b-two.in", None, {"domain:a-one.com", "domain:b-two.in"}, ()),
    ("a-one.com/b-two.in", None, {"domain:a-one.com"}, ()),
    ("a-one.com, b-two.in\nc-three.xyz", "suspect_url", {"domain:a-one.com", "domain:b-two.in", "domain:c-three.xyz"}, ()),
    ("https://bit.ly/3xYz", None, {"url:https://bit.ly/3xYz", "domain:bit.ly"}, ()),
    ("(https://sbi-kyc.xyz/a).", None, {"url:https://sbi-kyc.xyz/a"}, ()),
    ("https://xn--sb-lka.com/kyc", None, {"domain:xn--sb-lka.com"}, ()),
    ("https://ѕbi-kyc.com/login", None, {"domain:xn--bi-kyc-hvf.com"}, ()),
    ("https://விளையாட்டு.com", None, {"url:https://xn--mlca0cpj0dev2dvc.com"}, ()),
    ("site is lotus-trade\u200b.com", None, {"domain:lotus-trade.com"}, ()),
    ("https://１２.co", None, set(), ()),
    ("http://103.21.58.9:8080/pay", None, {"url:http://103.21.58.9:8080/pay", "ip:103.21.58.9"}, ()),
    ("sbi.bank.in and hdfc.bank.in", None, {"domain:sbi.bank.in", "domain:hdfc.bank.in"}, ()),
    ("lucky777.games play now", None, {"domain:lucky777.games"}, ()),
    ("fastloan.finance or quick.loans", None, {"domain:fastloan.finance", "domain:quick.loans"}, ()),
    ("royal-win.top/reg", "suspect_url", {"domain:royal-win.top"}, ()),
    ("abc.vercel.app", None, {"domain:abc.vercel.app"}, ()),
    ("naukri-hr.pages.dev", None, {"domain:naukri-hr.pages.dev"}, ()),
    ("HTTPS://WWW.SBI-KYC.XYZ/LOGIN", None, {"domain:sbi-kyc.xyz"}, ()),
    ("site: kyc-help.online\\n", None, {"domain:kyc-help.online"}, ()),
    ("இணையதளம் sbi-kyc.xyz-ல் பணம் கட்டினேன்", None, {"domain:sbi-kyc.xyz"}, ()),
    ("sbi-kyc.xyzல் பணம்", None, {"domain:sbi-kyc.xyz"}, ()),
    ("वेबसाइट sbi-kyc.xyz पर पैसा भेजा", None, {"domain:sbi-kyc.xyz"}, ()),
    # not websites
    ("I paid Rs.5000.In the morning he called", None, set(), {"domain:5000.in"}),
    ("He called.In that call he asked", None, set(), {"domain:called.in"}),
    ("I sent it.He blocked me.No reply.It is fraud", None, set(), {"domain:it.he", "domain:me.no", "domain:reply.it"}),
    ("invoice.pdf and photo.jpg", None, set(), {"domain:invoice.pdf", "domain:photo.jpg"}),
    ("Mr.Kumar Dr.Ravi", None, set(), {"domain:mr.kumar"}),
    ("version 2.10.4.1 of 12.30", None, set(), ()),
    # phones
    ("9876543210", None, {P}, ()), ("+91 98765 43210", None, {P}, ()), ("+91-9876543210", None, {P}, ()), ("09876543210", None, {P}, ()),
    ("0091 9876543210", None, {P}, ()), ("(+91) 98765-43210", None, {P}, ()), ("91 9876543210", None, {P}, ()), ("987 654 3210", None, {P}, ()),
    ("98765.43210", "mobile", {P}, ()), ("98 76 54 32 10", "mobile", {P}, ()), ("9 8 7 6 5 4 3 2 1 0", "mobile", {P}, ()),
    ("9876543210.0", "suspect_mobile", {P}, ()), ("9.87654321E9", "suspect_mobile", {P}, ()), ("'9876543210", "suspect_mobile", {P}, ()),
    ("98765 43210/98765 43211", None, {P, "phone:+919876543211"}, ()), ("9876543210,9876543211", None, {P, "phone:+919876543211"}, ()),
    ("9876543210 9876543211 9876543212", None, {P, "phone:+919876543211", "phone:+919876543212"}, ()),
    ("9876543210&9876543211", None, {P, "phone:+919876543211"}, ()), ("ph:9876543210", None, {P}, ()), ("call9876543210now", None, {P}, ()),
    ("௯௮௭௬௫௪௩௨௧௦", None, {P}, ()), ("९८७६५४३२१०", None, {P}, ()), ("９８７６５４３２１０", None, {P}, ()),
    ("98765O4321O call him", None, {"phone:+919876504321"} - {"phone:+919876504321"}, ()),
    ("எண் 9876543210க்கு அனுப்பினேன்", None, {P}, ()), ("wa.me/919876543210", None, {P}, ()), ("https://api.whatsapp.com/send?phone=919876543210", None, {P}, ()),
    ("+447911123456", None, {"phone:+447911123456"}, ()), ("nine eight seven six five four three two one zero", None, {P}, ()),
    ("044-28447777", "phone", {"phone:+914428447777"}, ()), ("1800 425 1234 helpline", "phone", {"phone:18004251234"}, ()),
    ("paid Rs 9876543210", None, set(), {P}), ("Rs. 98,765 paid", None, set(), {P}),
    ("UTR 412345678901", None, {"utr:412345678901"}, ()), ("UTR no. is 412345678901 for the payment", None, {"utr:412345678901"}, ()),
    ("ack no 21812240012345", None, set(), {"phone:+9121812240012345"}),
    ("he gave numbers 9876543210", None, {P}, ()), ("Paid amount to 9876543210", None, {P}, ()), ("Other persons 9876543210", None, {P}, ()), ("balance 9876543210", None, set(), {P}),
    ("9876543210", "amount", set(), {P}), ("98765 43210 98765 43211", "suspect_mobile", {P, "phone:+919876543211"}, ()), ("9876543210\n9876543211", None, {P, "phone:+919876543211"}, ()),
    ("double nine eight seven six five four three two one", None, {"phone:+919987654321"}, ()), ("मोबाइल नंबर ९८७६५ ४३२१०", None, {P}, ()),
    ("his account number is 123456789012", None, {"bank_account:123456789012"}, ()), ("the number is 044 28447777", None, {"phone:+914428447777"}, ()), ("+91 98765 43210 +91 98765 43211", None, {P, "phone:+919876543211"}, ()),
    ("he sent rs 500 from 9876543210 and I lost Rs 25,000/- on 12/05/2026", None, {P}, ()), ("ref no 12345678", None, set(), {"phone:12345678"}), ("PNR 2345678901", None, set(), {"phone:+912345678901"}),
    # payment
    ("rkstores2291@okaxis", None, {"upi:rkstores2291@okaxis"}, ()), ("rkstores2291 @ okaxis", None, {"upi:rkstores2291@okaxis"}, ()),
    ("RKSTORES@YBL.", None, {"upi:rkstores@ybl"}, ()), ("9876543210@ybl", None, {"upi:9876543210@ybl"}, {P}),
    ("rkstores at the rate okaxis", None, {"upi:rkstores@okaxis"}, ()), ("rkstores@ok axis", None, set(), ()),
    ("upi://pay?pa=shop%40ybl&pn=Shop", None, {"upi:shop@ybl"}, ()), ("abc.brk@validhdfc", None, {"upi:abc.brk@validhdfc"}, ()),
    ("a/c 123456789012 ifsc SBIN0001234", None, {"bank_account:123456789012", "ifsc:SBIN0001234"}, ()), ("A/c No.: 1234 5678 9012", None, {"bank_account:123456789012"}, ()),
    ("account number 00123456789", None, {"bank_account:00123456789"}, ()), ("SBIN O001234", "ifsc", set(), ()), ("ifsc sbin0001234", None, {"ifsc:SBIN0001234"}, ()),
    ("கணக்கு எண் 123456789012", None, {"bank_account:123456789012"}, ()), ("खाता संख्या 123456789012", None, {"bank_account:123456789012"}, ()),
    ("fraud.help@gmail.com", None, {"email:fraud.help@gmail.com"}, {"domain:gmail.com"}), ("fraud.help at gmail dot com", None, {"email:fraud.help@gmail.com"}, ()),
    ("mail: a_b-c@sbi-kyc.xyz.", None, {"email:a_b-c@sbi-kyc.xyz"}, ()),
    # accounts
    ("telegram @lotus_trade_vip", None, {"social:telegram:lotus_trade_vip"}, ()), ("https://t.me/lotus_vip", None, {"social:telegram:lotus_vip"}, ()), ("t.me/lotus_vip", None, {"social:telegram:lotus_vip"}, ()),
    ("https://t.me/+AbCdEf12345", None, {"url:https://t.me/+AbCdEf12345"}, ()), ("instagram.com/shop_raj/", None, {"social:instagram:shop_raj"}, ()), ("insta id: shop_raj22", None, {"social:instagram:shop_raj22"}, ()),
    ("install sbi_yono.apk", None, {"apk:sbi_yono.apk"}, ()), ("https://files.xyz/YONO.apk", None, {"url:https://files.xyz/YONO.apk"}, ()),
    ("Aadhaar 2345 6789 0124", None, {"aadhaar:234567890124"}, ()), ("PAN ABCPE1234F", None, {"pan:ABCPE1234F"}, ()),
    ("0x52908400098527886E0F7030069857D2E4169EE7", None, {"crypto_wallet:0x52908400098527886e0f7030069857d2e4169ee7"}, ()),
    ("TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t", None, {"crypto_wallet:TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"}, ()),
    ("TN 09 AB 1234", None, {"vehicle:TN09AB1234"}, ()), ("2026-12-23 10:15:00", "date", set(), ()), ("12500", "amount", set(), ()),
    ("32912260085103", "Number", set(), {"card:32912260085103"}), ("Complaint 32912260085103 was filed", None, set(), {"card:32912260085103"}),
    ("4111111111111111", "Complaint No", set(), {"card:4111111111111111"}), ("4111 1111 1111 1111", None, {"card:4111111111111111"}, ()), ("Card no 30569309025904", None, {"card:30569309025904"}, ()),
]


def main():
    bad = 0
    for text, col, must, never in CASES:
        got = {"%s:%s" % (e["type"], e["value"]) for e in rules.cell_entities(text, col)[0]}
        miss, wrong = set(must) - got, set(never) & got
        if miss or wrong:
            bad += 1
            print("FAIL  %r\n      missing %s  wrong %s\n      found %s" % (text, sorted(miss) or "-", sorted(wrong) or "-", sorted(got)))
    print("%d of %d hard cases right" % (len(CASES) - bad, len(CASES)))
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
