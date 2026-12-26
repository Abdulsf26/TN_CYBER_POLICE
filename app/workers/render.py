"""Write PDF, DOCX and XLSX files. PDFs are printed by the sandboxed browser with scripts and network switched off.

stdin: {"op": "pdf"|"docx"|"xlsx"|"thumb", ...}    usage: python -m app.workers.render <out.json>
"""
import json
import os
import pathlib
import sys


def pdf(j):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(chromium_sandbox=not os.environ.get("PATROL_NO_SANDBOX"))
        c = b.new_context(java_script_enabled=False, offline=True)
        page = c.new_page()
        page.set_content(pathlib.Path(j["html"]).read_text(encoding="utf-8"), wait_until="load", timeout=120000)
        foot = '<div style="font:8px Arial;color:#555;width:100%;padding:0 14mm;display:flex;justify-content:space-between"><span>' + j["footer"] + '</span><span>Page <span class="pageNumber"></span> of <span class="totalPages"></span></span></div>'
        page.pdf(path=j["out"], format="A4", print_background=True, display_header_footer=True, header_template="<span></span>", footer_template=foot,
                 margin={"top": "14mm", "bottom": "17mm", "left": "14mm", "right": "14mm"})
        b.close()


def thumb(j):
    """Smaller JPEG copies for the report; the originals stay untouched in the evidence folder."""
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = 80_000_000
    for src, dst in j["images"]:
        with Image.open(src) as im:
            im = im.convert("RGB")
            im = im.crop((0, 0, im.width, min(im.height, int(im.width * 1.15))))
            im.thumbnail((1000, 1200))
            im.save(dst, "JPEG", quality=78)


def docx(j):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt, RGBColor
    d = Document()
    s = d.sections[0]
    s.page_width, s.page_height = Cm(21), Cm(29.7)
    s.left_margin = s.right_margin = Cm(2.2)
    s.top_margin = s.bottom_margin = Cm(2)
    st = d.styles["Normal"]
    st.font.name, st.font.size = "Calibri", Pt(11)
    st.paragraph_format.space_after = Pt(6)
    for x in j["blocks"]:
        k = x["kind"]
        if k == "table":
            t = d.add_table(rows=0, cols=2)
            t.style = "Table Grid"
            for a, b in x["rows"]:
                c = t.add_row().cells
                c[0].width, c[1].width = Cm(4.6), Cm(12)
                c[0].text, c[1].text = "", b
                c[0].paragraphs[0].add_run(a).bold = True
            d.add_paragraph()
            continue
        p = d.add_paragraph(style="List Number" if k == "item" else None)
        r = p.add_run(x["text"])
        if k == "title":
            p.alignment, r.bold, r.font.size = WD_ALIGN_PARAGRAPH.CENTER, True, Pt(13)
        elif k == "center":
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif k == "draft":
            p.alignment, r.bold, r.font.color.rgb = WD_ALIGN_PARAGRAPH.CENTER, True, RGBColor(0xA3, 0x26, 0x1F)
        elif k == "head":
            r.bold = True
            p.paragraph_format.space_before, p.paragraph_format.keep_with_next = Pt(8), True
    s.footer.paragraphs[0].text = j["footer"]
    d.save(j["out"])


def xlsx(j):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    wb.remove(wb.active)
    for sh in j["sheets"]:
        ws = wb.create_sheet(sh["name"][:31])
        for i, row in enumerate([sh["head"], *sh["rows"]], 1):
            for n, v in enumerate(row, 1):
                c = ws.cell(i, n)
                if isinstance(v, str):
                    v = "".join(ch for ch in v if ch >= " " or ch in "\n\t")[:32000]
                c.value = v
                if isinstance(v, str):
                    c.data_type = "s"  # never a formula, whatever the text starts with
                c.alignment = Alignment(wrap_text=True, vertical="top")
                if i == 1:
                    c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="12283F")
        for n in range(1, len(sh["head"]) + 1):
            longest = max([len(str(r[n - 1] if r[n - 1] is not None else "")) for r in [sh["head"], *sh["rows"]]] or [8])
            ws.column_dimensions[get_column_letter(n)].width = min(48, max(12, longest + 2))
        ws.freeze_panes = "A2"
        if sh["rows"]:
            ws.auto_filter.ref = ws.dimensions
    wb.save(j["out"])


if __name__ == "__main__":
    try:
        job = json.load(sys.stdin)
        {"pdf": pdf, "docx": docx, "xlsx": xlsx, "thumb": thumb}[job["op"]](job)
        res = {"ok": True}
    except ImportError as e:
        res = {"ok": False, "error": "%s is not installed yet. Open Setup." % e.name}
    except Exception as e:
        res = {"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:300])}
    pathlib.Path(sys.argv[1]).write_text(json.dumps(res), encoding="utf-8")
