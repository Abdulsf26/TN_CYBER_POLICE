"""Rebuild demo/samples. Every person, number and account here is invented. Run with .venv/bin/python -m demo.make_samples"""
import csv
import random
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFont

D = Path(__file__).parent / "samples"
R = random.Random(7)
MULE, HELP, UPI, ACC = "9000054321", "9000012345", "helpdesk.kyc@okaxis", "50100999888777"
T0 = datetime(2026, 12, 1, 9, 15)


def write(name, rows):
    with open(D / name, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)


def picture(name, lines, size, bg, fg):
    im = Image.new("RGB", size, bg)
    d, y = ImageDraw.Draw(im), 30
    for text, px in lines:
        d.text((30, y), text, fill=fg, font=ImageFont.load_default(px))
        y += int(px * 1.7)
    im.save(D / name)


def old_records(p):
    """Earlier records of an office, to try Connections, Link a database, with."""
    p.unlink(missing_ok=True)
    c = sqlite3.connect(p)
    c.execute("CREATE TABLE old_complaints(record_no TEXT, reported_on TEXT, fraud_category TEXT, website TEXT, server_ip TEXT, name_servers TEXT, upi_id TEXT, suspect_mobile TEXT, status TEXT, victim_name TEXT, narrative TEXT)")
    c.executemany("INSERT INTO old_complaints VALUES(?,?,?,?,?,?,?,?,?,?,?)", [
        ("PR-2025-0114", "2025-11-03", "Bank impersonation", "http://sbi-kyc-verify.test/login", "203.0.113.66", "ns1.shady-dns.example", "9000054321@ybl", "9000012345", "Notice sent", "Practice Person A", "Caller asked to update KYC and pay a small fee."),
        ("PR-2025-0131", "2025-11-19", "Shopping fraud", "https://mega-diwali-sale.test", "198.51.100.40", "ns1.plain-dns.example", "rkstores2291@okaxis", "9000067890", "Closed", "Practice Person B", "Paid for a phone that never arrived."),
        ("PR-2025-0177", "2025-12-08", "Investment fraud", "https://lotus-fx.test", "203.0.113.67", "ns1.shady-dns.example", "", "", "Open", "Practice Person C", "Was told to send USDT to TZJmwogtvK6vaZN1zLWszReSvFen9ApDhr, group https://t.me/practice_lotus_vip_demo"),
        ("PR-2025-0190", "2025-12-15", "Job fraud", "", "", "", "easytask.hr@okicici", "9000067890", "Open", "Practice Person D", "Task job, asked for a deposit."),
        ("PR-2025-0202", "2025-12-20", "Other", "https://plain-shop.test", "192.0.2.99", "ns1.plain-dns.example", "", "", "Closed", "Practice Person E", "No connection to the others.")])
    c.execute("CREATE TABLE officers(id INTEGER, name TEXT)")
    c.commit()
    c.close()


def main():
    D.mkdir(exist_ok=True)
    write("complaints.csv", [["complaint_id", "date", "victim_name", "description"],
        ["CMP-1001", "2026-12-02", "Asha Verma", "Got SMS to update KYC at http://secure-kyc-update.test/ then a man called from +91 90000 12345"],
        ["CMP-1002", "2026-12-02", "Rahul Nair", "Paid Rs. 499 to %s and later 48,000 was debited, UTR 634512345678" % UPI],
        ["CMP-1003", "2026-12-03", "Meena Pillai", "Caller said he was Inspector Arjun Mehta from Mumbai Customs and told me to stay on video"],
        ["CMP-1004", "2026-12-03", "Imran Shaikh", "They asked me to install YONO_KYC_Helper.apk and share the code shown on screen"],
        ["CMP-1005", "2026-12-04", "Divya Rao", "Money went to account %s IFSC HDFC0001234, he also gave hxxps://pay-refund[.]example/claim" % ACC],
        ["CMP-1006", "2026-12-05", "Karthik S", "I do not remember the details, it happened very fast"]])
    wb = Workbook()
    ws = wb.active
    ws.title = "CDR"
    ws.append(["A Party", "B Party", "Call Date", "Duration", "IMEI", "Cell ID"])
    victims = ["98400%05d" % R.randrange(10**5) for _ in range(12)]
    for i in range(60):
        a, b = (HELP, R.choice(victims)) if i % 4 else (HELP, MULE)
        ws.append([int(a), int(b), T0 + timedelta(minutes=37 * i), R.randrange(12, 900), "490154203237518", "404-40-%d" % R.randrange(1000, 9999)])
    wb.save(D / "call_records.xlsx")
    write("upi_transactions.csv", [["Txn Date", "UTR", "Payer VPA", "Payee VPA", "Amount"]] + [
        [(T0 + timedelta(hours=i)).strftime("%d-%m-%Y %H:%M"), 634512345678 + i * 7919, "victim%02d@oksbi" % i, UPI if i % 3 else "mule.%s@ybl" % MULE, R.randrange(499, 60000)] for i in range(24)])
    write("call_records_wrong_columns.csv", [["Name", "City", "Amount"], ["Asha", "Chennai", "499"], ["Rahul", "Kochi", "48000"]])
    (D / "invoice.pdf").write_bytes(b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 120 + b"PE\x00\x00 harmless demo: a program header renamed to .pdf")
    picture("chat_screenshot.png", [("KYC Support", 30), ("Sir your SIM will be blocked today", 24), ("Pay 499 to " + UPI, 24), ("Call 90000 12345 now", 24), ("Refund a/c " + ACC, 24)], (720, 330), "#e7f5e9", "#111")
    picture("banner.png", [("Scan or pay to UPI ID", 34), ("backup.kyc@ybl", 44), ("Call 90000 54321", 34)], (800, 260), "#fff3c4", "#222")
    old_records(D / "previous_records.db")
    p = D / "bank_records.db"
    p.unlink(missing_ok=True)
    c = sqlite3.connect(p)
    c.execute("CREATE TABLE beneficiaries(id INTEGER, holder_name TEXT, account_no TEXT, ifsc TEXT, mobile TEXT, opened_on TEXT)")
    c.executemany("INSERT INTO beneficiaries VALUES(?,?,?,?,?,?)", [(1, "Suresh Demo", ACC, "HDFC0001234", MULE, "2026-10-11"), (2, "Latha Demo", "50100111222333", "HDFC0004321", "9000067890", "2024-02-01")])
    c.commit()
    c.close()
    ncrp()
    facts()


def ncrp():
    """A daily NCRP export, a practice blacklist and a QR code, for the automation."""
    import cv2
    ok, png = cv2.imencode(".png", cv2.resize(cv2.copyMakeBorder(cv2.QRCodeEncoder.create().encode("upi://pay?pa=rkstores2291@okaxis&am=1999&cu=INR&tn=Order"), 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=255), None, fx=8, fy=8, interpolation=cv2.INTER_NEAREST))
    (D / "qr.png").write_bytes(png.tobytes())
    wb = Workbook()
    ws = wb.active
    ws.title = "NCRP"
    ws.append(["Acknowledgement No", "Complaint Date", "Category", "Sub Category", "Crime Additional Information", "Suspect Name", "Suspect Mobile", "Suspect URL", "Suspect UPI ID", "Suspect Social Media", "District", "Amount Lost"])
    rows = [
        ("Online Financial Fraud", "Internet Banking Related Fraud", "I got an SMS that my SBI account will be blocked. I opened http://sbi-kyc-update.test/ and entered my customer id, password and OTP. Rs 48,000 was debited. My number is 98400 11223.", "", "9000012345", "http://sbi-kyc-update.test/", "9000054321@ybl", "", 48000),
        ("Online Financial Fraud", "UPI Related Frauds", "Received link sbi-kyc-update dot test by SMS for KYC update. They took Rs 499 by UPI and then the money from my bank account was gone.", "", "", "", "9000054321@ybl", "", 25499),
        ("Online Financial Fraud", "Investment Fraud", "Added to a Telegram group @practice_lotus_vip_demo. They showed profit on https://lotus-trade.test/ and asked USDT deposit. Now withdraw is not possible without paying tax.", "Lotus Trade", "", "http://lotus-trade.test/", "", "@practice_lotus_vip_demo", 350000),
        ("Online Financial Fraud", "Investment Fraud", "Trading website hxxp://lotus-trade-vip[.]test gave false profit. I invested 2 lakh rupees in crypto. Manager's telegram id is practice_lotus_vip_demo", "", "9000067890", "", "", "", 200000),
        ("Online Financial Fraud", "E-Commerce Fraud", "Saw an ad on Instagram @festive.megasale and ordered a phone from http://offer-link.test/ which opened a sale page. Paid Rs 1999 by scanning QR. Product not delivered.", "", "", "http://festive-megasale.test/", "rkstores2291@okaxis", "instagram.com/festive.megasale", 1999),
        ("Online Financial Fraud", "Loan App Fraud", "Applied for loan on http://quick-loan-desk.test/ and paid processing fee Rs 2500 to account 50100999888777. No loan was given. I sent it from my account 50100111222333.", "Suresh Demo", "", "", "", "", 2500),
        ("Online Financial Fraud", "Job Fraud", "Got WhatsApp message for part-time job. Website is easytask-jobs.test . Paid registration fee to easytask.hr@okicici and then they asked for gift card.", "", "9000067890", "", "easytask.hr@okicici", "", 5999),
        ("Online Financial Fraud", "Phishing", "E-mail said income tax refund is approved with link http://incometax-refund-desk.test/ . I typed PAN and card details.", "", "", "http://incometax-refund-desk.test/", "", "", 15490),
        ("Online Gambling", "Online Betting", "Lost money on betting website http://lucky-bet777.test/ , it is still running and my son is addicted.", "", "", "http://lucky-bet777.test/", "luckybet777.pay@ybl", "", 60000),
        ("Online Financial Fraud", "E-Commerce Fraud", "I ordered a book from http://chennai-books.test/ and it came two days late. Later I received it.", "", "", "", "", "", 0),
        ("Online Financial Fraud", "Phishing", "The page http://missing-site.invalid/ asked for my card. It does not open any more.", "", "", "", "", "", 0),
        ("Other Cyber Crime", "Fake Call", "Caller said he was Inspector Arjun Mehta from Mumbai Customs and told me to stay on video. I did not pay.", "Arjun Mehta", "9000054321", "", "", "", 0),
    ]
    for i, (cat, subc, info, name, mob, url, upi, soc, amt) in enumerate(rows):
        ws.append(["3301226%07d" % (418 + i * 37), (T0 + timedelta(days=20, minutes=41 * i)).strftime("%d-%m-%Y %H:%M"), cat, subc, info, name, mob, url, upi, soc, R.choice(["Chennai", "Coimbatore", "Madurai", "Salem"]), amt])
    wb.save(D / "ncrp_daily_2026-12-22.xlsx")
    write("practice_blacklist.csv", [["type", "value", "status", "category", "reason", "date", "action", "action_date", "ref"],
        ["domain", "lotus-trades.test", "blacklisted", "Investment fraud", "Same operators, earlier name", "2026-10-04", "", "", "PB-101"], ["domain", "sbi-kyc-verify.test", "blacklisted", "Phishing", "Copied bank login", "2026-11-18", "Hosting suspended", "2026-11-20", "PB-114"],
        ["domain", "quick-loan-desk.test", "reported", "Loan fraud", "Two reports in November", "2026-11-25", "", "", "PB-120"], ["domain", "lucky-bet777.test", "blacklisted", "Betting", "Online money game", "2026-12-01", "Blocking requested", "2026-12-05", "PB-131"],
        ["ip", "203.0.113.66", "blacklisted", "Hosting of fraud pages", "Eleven fraud pages since September", "2026-12-02", "", "", "PB-133"], ["upi", "9000054321@ybl", "reported", "Mule account", "Named in five complaints", "2026-12-08", "", "", "PB-140"], ["domain", "chennai-books.test", "whitelisted", "", "Checked by the desk, genuine shop", "2026-09-10", "", "", "PB-090"]])


def facts():
    """Invented domain details for the practice websites. Addresses come from the ranges reserved for documentation."""
    import hashlib
    import json

    def f(ip, org, asn, days, registrar, ns, cert=None, **k):
        made = (datetime(2026, 12, 23) - timedelta(days=days)).strftime("%Y-%m-%dT08:00:00")
        return {"registration": {"registrar": registrar, "created": made, "expires": made.replace(made[:4], str(int(made[:4]) + 1), 1), "status": ["client transfer prohibited"], "nameservers": ns, "abuse_email": "abuse@registrar.example", "registrant": [], "registrant_hidden": True, "contact_email": None, **k},
                "dns": {"A": [ip], "AAAA": [], "CNAME": [], "NS": ns, "MX": ["10 mail." + ns[0].split(".", 1)[1]], "TXT": []}, "dns_errors": [], "ips": [{"ip": ip, "organisation": org, "as_name": org, "asn": asn, "country": "ZZ", "abuse_email": "abuse@hosting.example"}],
                "tls": {"error": "no HTTPS service"} if not cert else {"trusted": True, "issuer": "Practice CA", "subject": "CN=" + cert, "valid_from": made, "valid_to": "2027-03-01T00:00:00", "names": [], "sha256": hashlib.sha256(cert.encode()).hexdigest()}}
    A, B = ("Practice Hosting One", "AS64500"), ("Practice Hosting Two", "AS64501")
    N1, N2 = ["ns1.shady-dns.example", "ns2.shady-dns.example"], ["ns1.plain-dns.example", "ns2.plain-dns.example"]
    lotus = f("203.0.113.66", *A, 41, "Practice Registrar A", N1, "lotus-shared")
    lotus["after_change"] = {k: v for k, v in f("198.51.100.23", *B, 41, "Practice Registrar B", N2, "lotus-new").items()}
    d = {"*": f("192.0.2.10", "Practice Hosting Three", "AS64502", 900, "Practice Registrar C", N2), "sbi-kyc-update.test": f("203.0.113.66", *A, 9, "Practice Registrar A", N1), "lotus-trade.test": lotus, "lotus-trade-vip.test": f("203.0.113.67", *A, 40, "Practice Registrar A", N1, "lotus-shared"),
         "festive-megasale.test": f("198.51.100.40", *B, 17, "Practice Registrar B", N2), "offer-link.test": f("198.51.100.40", *B, 16, "Practice Registrar B", N2), "quick-loan-desk.test": f("198.51.100.51", *B, 120, "Practice Registrar B", N2), "easytask-jobs.test": f("198.51.100.52", *B, 33, "Practice Registrar B", N2),
         "incometax-refund-desk.test": f("203.0.113.66", *A, 6, "Practice Registrar A", N1), "lucky-bet777.test": f("198.51.100.77", *B, 300, "Practice Registrar B", N2), "lucky-bet778.test": f("198.51.100.78", *B, 13, "Practice Registrar B", N2), "luckybet777.test": f("203.0.113.90", *A, 2, "Practice Registrar B", N2), "lucky-bet779.test": f("203.0.113.91", *A, 1, "Practice Registrar B", N2),
         "chennai-books.test": f("192.0.2.80", "Practice Hosting Three", "AS64502", 3900, "Practice Registrar C", N2, "chennai-books.test", registrant=["Chennai Books"], registrant_hidden=False)}
    (D / "domain_info.json").write_text(json.dumps(d, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
