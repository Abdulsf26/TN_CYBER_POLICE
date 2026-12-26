#!/usr/bin/env python3
"""Excel and other table files as they really arrive: title lines, merged headings, no headings, hidden links, wrong extensions.

Each made-up file is imported the normal way into an empty data folder and the result is compared with what must be found.
Run: .venv/bin/python tests/check_excel.py
"""
import datetime
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["PATROL_DATA"] = tempfile.mkdtemp(prefix="patrol_excel_")

import openpyxl  # noqa: E402

from app import config, pipeline, store  # noqa: E402

D = Path(os.environ["PATROL_DATA"]) / "made"
D.mkdir()
H=['Ack No','Complaint Date','Crime Additional Information','Suspect Mobile','Suspect URL']
R=['33012260000418',datetime.datetime(2026,12,21,9,15),'I opened http://sbi-kyc-update.test/ and paid',9876543210.0,'sbi-kyc-update.test']
def wb(rows,name,more=None):
    w=openpyxl.Workbook();s=w.active
    for r in rows:s.append(r)
    if more:more(w,s)
    w.save(D/name)
wb([H,R],'plain.xlsx')
wb([['TAMIL NADU CYBER CRIME WING'],['Daily NCRP report 21-12-2026'],[],H,R,[None,'Total',None,1]],'title.xlsx',lambda w,s:s.merge_cells('A1:E1'))
wb([['Complaint',None,None,'Suspect',None],H,R],'group.xlsx')
wb([['https://a-one.xyz'],['https://b-two.xyz'],['c-three.shop']],'only_urls.xlsx')
wb([['Website'],['a-one.xyz'],['b-two.xyz']],'one_col.xlsx')
wb([[9876543210],[9876543211]],'only_numbers.xlsx')
wb([H+['Suspect Mobile'],R+['9876543211']],'dup.xlsx')
def hl(w,s):
    s['E2']='click here';s['E2'].hyperlink='https://hidden-link.xyz/pay';s['F2']='=HYPERLINK("https://formula-link.xyz","open")';s['G2']='=1+1'
    s['D2'].number_format='0000000000000';w.create_sheet('Read me').append(['Instructions: fill every column']);x=w.create_sheet('More');x.append(H);x.append(R);x.sheet_state='hidden'
wb([H,R],'links.xlsx',hl)
wb([['Acknowlegement Number','Dt','Crime Addl Information','Accused No'],['330',1,'long text '*10,'+91 98765-43210']],'typo.xlsx')
wb([['S.No','Petitioner story','Fraud no.'],[1,'He called me and told me to open www.fake-kyc.top and I lost the money that I saved for years','98765 43210 / 98765 43211']],'nostory.xlsx')
open(D/'web.xls','w',encoding='utf-8').write('<html><body><table border=1><tr><th colspan=2>Report</th></tr><tr><th>Ack No</th><th>Crime Additional Information</th><th>Suspect URL</th></tr><tr><td>3301</td><td>paid &amp; lost</td><td><a href="https://real-link.xyz/x">open</a></td></tr></table></body></html>')
open(D/'text.xls','w',encoding='utf-8').write('Ack No\tCrime Additional Information\n3301\tsite www.bad-one.xyz\n')
open(D/'x2003.xls','w',encoding='utf-8').write('<?xml version="1.0"?><Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet" xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet"><Worksheet ss:Name="S"><Table><Row><Cell><Data ss:Type="String">Ack No</Data></Cell><Cell ss:Index="3"><Data ss:Type="String">Suspect URL</Data></Cell></Row><Row><Cell><Data ss:Type="String">33</Data></Cell><Cell ss:Index="3" ss:HRef="https://xml-link.xyz"><Data ss:Type="String">go</Data></Cell></Row></Table></Worksheet></Workbook>')
shutil.copy(D / 'plain.xlsx', D / 'renamed.xls')
shutil.copy(D / 'plain.xlsx', D / 'plain.xlsm')
open(D/'semi.csv','w',encoding='utf-8-sig').write('NCRP REPORT\nAck No;Date;Crime Additional Information;Suspect URL\n331;21/12/2026;"paid, lost; all";a-one.xyz\n')
open(D/'u16.csv','w',encoding='utf-16').write('Ack No\tCrime Additional Information\n331\tதளம் a-one.xyz\n')
with zipfile.ZipFile(D/'calc.ods','w') as z:
    z.writestr('mimetype','application/vnd.oasis.opendocument.spreadsheet');z.writestr('content.xml','<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><office:body><office:spreadsheet><table:table table:name="S"><table:table-row><table:table-cell><text:p>Ack No</text:p></table:table-cell><table:table-cell><text:p>Mobile</text:p></table:table-cell><table:table-cell table:number-columns-repeated="16000"/></table:table-row><table:table-row><table:table-cell><text:p>331</text:p></table:table-cell><table:table-cell office:value-type="float" office:value="9876543210"><text:p>9.88E9</text:p></table:table-cell></table:table-row><table:table-row table:number-rows-repeated="1048000"><table:table-cell/></table:table-row></table:table></office:spreadsheet></office:body></office:document-content>')

wb([["புகார் எண்", "தேதி", "புகார் விவரம்"], ["77", "21/12/2026", "a-one.xyz என்ற தளம்"]], "tamil.xlsx")
wb([["शिकायत संख्या", "दिनांक", "विवरण"], ["78", "21/12/2026", "a-one.xyz पर पैसे भेजे"]], "hindi.xlsx")
wb([H] + [[str(33012260000000 + i), 46377 + i % 3, "He sent site%d-pay.xyz to me" % i, 9800000000 + i, ""] for i in range(3000)], "big.xlsx")
open(D / "empty.csv", "w").close()
wb([H], "head_only.xlsx")

S = {"url:http://sbi-kyc-update.test/", "domain:sbi-kyc-update.test", "phone:+919876543210"}
WANT = {  # file: (complaints, identifiers that must be there, first complaint number)
    "plain.xlsx": (1, S, "33012260000418"), "title.xlsx": (1, S, "33012260000418"), "group.xlsx": (1, S, "33012260000418"), "renamed.xls": (1, S, "33012260000418"), "plain.xlsm": (1, S, "33012260000418"),
    "only_urls.xlsx": (3, {"domain:a-one.xyz", "domain:c-three.shop"}, "AUTO-"), "one_col.xlsx": (2, {"domain:a-one.xyz", "domain:b-two.xyz"}, "AUTO-"), "only_numbers.xlsx": (2, {"phone:+919876543210", "phone:+919876543211"}, "AUTO-"),
    "dup.xlsx": (1, S | {"phone:+919876543211"}, "33012260000418"), "links.xlsx": (1, S | {"domain:hidden-link.xyz", "domain:formula-link.xyz"}, "33012260000418"), "typo.xlsx": (1, {"phone:+919876543210"}, "330"),
    "nostory.xlsx": (1, {"domain:fake-kyc.top", "phone:+919876543210", "phone:+919876543211"}, "AUTO-"), "web.xls": (1, {"domain:real-link.xyz"}, "3301"), "text.xls": (1, {"domain:bad-one.xyz"}, "3301"), "x2003.xls": (1, {"domain:xml-link.xyz"}, "33"),
    "semi.csv": (1, {"domain:a-one.xyz"}, "331"), "u16.csv": (1, {"domain:a-one.xyz"}, "331"), "calc.ods": (1, {"phone:+919876543210"}, "331"), "big.xlsx": (3000, {"domain:site2999-pay.xyz"}, "33012260000000"),
    "tamil.xlsx": (1, {"domain:a-one.xyz"}, "77"), "hindi.xlsx": (1, {"domain:a-one.xyz"}, "78"),
    "empty.csv": (0, set(), None), "head_only.xlsx": (0, set(), None)}

store.start() if hasattr(store, "start") else store.init()
bad = 0
for name, (n, ids, ref) in WANT.items():
    store.run("DELETE FROM complaints")  # the test files share one number, which can exist only once
    cid = store.create_case(name, "test", "test")
    up = D / ("up_" + name)
    shutil.copy(D / name, up)
    pipeline.import_file(cid, name, up, "data", "ncrp", "rules", wait=True)
    src = store.one("SELECT * FROM sources WHERE case_id=?", cid)
    comp = store.rows("SELECT * FROM complaints WHERE case_id=? ORDER BY id", cid)
    got = {"%s:%s" % (e["type"], e["value"]) for e in store.rows("SELECT type, value FROM entities WHERE case_id=?", cid)}
    good = len(comp) == n and ids <= got and (not comp or comp[0]["ref"].startswith(ref) and comp[0]["narrative"]) and src["status"] == ("processed" if n else src["status"])
    bad += not good
    print("PASS" if good else "FAIL", name, "" if good else (src["status"], len(comp), comp[:1], ids - got, src["steps"][-300:]))
from app import validate as V
wrong=[x for x in ('46379','46379.385','23-12-2026','23-12-2026 21:15','23-Dec-2026','23/12/26','12/23/2026','23.12.2026','2026-12-23 09:15:00+05:30','Dec 23, 2026') if not V.parse_date(x) or V.parse_date(x).strftime('%d%m%Y')!='23122026']
if wrong: print('FAIL dates',wrong);sys.exit(1)
print("%d of %d files read correctly" % (len(WANT) - bad, len(WANT)))
shutil.rmtree(os.environ["PATROL_DATA"], ignore_errors=True)
sys.exit(bool(bad))
