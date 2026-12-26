"""The demonstration file with three complaints: one genuine website, two that are on public scam lists. Numbers and stories are invented; the websites are real."""
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

ROWS = [
    ("32912260084517", "21-12-2026", "Investment / Trading Fraud",
     "I lost Rs 48,500 in share trading in one week. I had opened my account on zerodha.com after seeing a video. A friend says every trading website is a scam. I want the police to check if this website is genuine."),
    ("32912260084962", "22/12/2026 21:40", "Investment / Trading Fraud",
     "An advertisement showed a famous person who earns daily profit with an AI trading robot. I registered at hxxps://stabletrader-ai[.]net and a manager told me to pay Rs 21,000 to desk.stabletrader.demo@okaxis. Now he asks for tax before I can withdraw my profit. UTR 635612340091."),
    (32912260085103, "2026-12-23", "Social Media Account Hacked",
     "எனக்கு ஒரு செய்தி வந்தது. The message said my page will be deleted in 24 hours for a copyright violation and I must appeal at account-status-restoration-2026[dot]bolt[dot]host. I typed my password and the code I received. After ten minutes I was logged out and my friends got messages asking for money."),
]
if __name__ == "__main__":
    b = Workbook()
    s = b.active
    s.title = "Complaints"
    s.append(["Number", "Date", "Category", "What was reported"])
    for r in ROWS:
        s.append(r)
    for c in s[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="790B13")
    for k, w in zip("ABCD", (20, 20, 30, 95)):
        s.column_dimensions[k].width = w
    for r in s.iter_rows(min_row=2):
        r[0].number_format = "0"
        for c in r:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    s.freeze_panes = "A2"
    b.save(Path(__file__).parent / "samples" / "three_complaints.xlsx")
