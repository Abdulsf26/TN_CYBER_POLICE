"""Turn an accepted file into plain tables. Runs as its own process, so a hostile file cannot take the app down.

usage: python -m app.workers.readers <path> <ext> <out.json>
"""
import csv
import io
import json
import re
import sys
import zipfile
from html.parser import HTMLParser

MAX_ROWS = 200_000


def cell(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        return str(int(v))
    if hasattr(v, "isoformat"):
        return v.isoformat(sep=" ") if hasattr(v, "hour") and hasattr(v, "year") else v.isoformat()
    if isinstance(v, float) and v.is_integer():
        return "%d" % v  # never 3.3E+16
    return re.sub(r"_x000[Dd]_", "", str(v)).strip()


# ---- where the headings are ----

DATA = re.compile(r"(?i)https?://|www\.|\S@\S|\d{6}|^\W*\d[\d.,/: -]*$|^[\w-]+(?:\.[\w-]+)*\.(?:com|in|org|net|xyz|shop|online|site|top|test|info|co|app|live)(?:/\S*)?$")
HEAD = re.compile(r"(?i)ack|complain|narrat|descri|detail|informat|suspect|accused|victim|mobile|phone|contact|website|url|link|domain|date|time|name|categor|amount|upi|account|a/c|bank|ifsc|utr|transaction|district|state|police|status|remark|e-?mail|s\.? ?no|serial|address|party|number|imei|புகார்|தேதி|பெயர்|எண்|शिकायत|दिनांक|नाम|नंबर")


def heading(raw):
    """Which row holds the headings? Reports often start with a title, a date and an empty row; some lists have no headings at all.

    Returns the position in raw, or None when the first row is already data."""
    top = raw[:30]
    full = [sum(bool(c) for c in r) for _, r in top]
    wide = sorted(full)[len(full) // 2] if len(full) > 2 else max(full)
    best, score = None, 0
    for i, (_, r) in enumerate(top[:20]):
        cells = [c for c in r if c]
        if len(cells) < max(1, .5 * wide) or len(cells) == 1 and wide > 1:
            continue
        data = sum(bool(DATA.search(c)) for c in cells) / len(cells)
        short = sum(len(c) <= 60 for c in cells) / len(cells)
        known = sum(bool(HEAD.search(c)) and len(c) <= 60 for c in cells) / len(cells)
        v = known * 2 + short - 3 * data - i * .04 + (.3 if len(set(cells)) == len(cells) else 0)
        if data < .34 and v > score:
            best, score = i, v
        if data >= .34 and best is not None:
            break  # the data has begun
    if best is None or len(raw) == 1 and score < 1.5:
        return None if any(DATA.search(c) for c in raw[0][1] if c) else 0
    return best


def decode(data):
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    if data[1:40:2].count(0) > 15:
        return data.decode("utf-16-le", "replace")
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            pass
    return data.decode("latin-1")


def table(name, raw):
    """Row numbers refer to the original file (1 = first line). notes: what was done to the headings, for the officer."""
    raw = [(i, r) for i, r in raw if any(r)]
    if not raw:
        return {"name": name, "kind": "table", "columns": [], "rows": [], "row_numbers": [], "ragged": [], "truncated": False}
    notes, at = [], heading(raw)
    if at is None:
        header = ["column %d" % (n + 1) for n in range(max(len(r) for _, r in raw[:200]))]
        notes.append("The sheet has no headings, so every row was read as data.")
        raw = [(0, header)] + raw
    else:
        if at:
            notes.append("The headings were found in row %d; %d line(s) above them are not data: %s" % (raw[at][0], at, " / ".join(" ".join(c for c in r if c) for _, r in raw[:at])[:200]))
        raw = raw[at:]
        header = list(raw[0][1])
        long = max((len(r) for _, r in raw[1:50]), default=0)
        header += [""] * (long - len(header))
    while header and not header[-1] and not any(len(r) >= len(header) and r[len(header) - 1] for _, r in raw[1:]):
        header.pop()
    seen = {}
    for n, c in enumerate(header):
        c = " ".join(c.split())
        k = re.sub(r"[^a-z0-9]+", "_", c.lower()).strip("_") or c
        if c and k in seen:
            seen[k] += 1
            notes.append("The heading '%s' is used more than once; the next one is called '%s (%d)'." % (c, c, seen[k]))
            c = "%s (%d)" % (c, seen[k])
        elif c:
            seen[k] = 1
        header[n] = c
    if at is not None:  # headings repeated on every printed page are not data
        again = [x for x in raw[1:] if [c for c in x[1] if c] == [c for c in raw[0][1] if c]]
        raw = [raw[0]] + [x for x in raw[1:] if x not in again] if again else raw
    width, rows, nums, ragged = len(header), [], [], []
    for i, r in raw[1:MAX_ROWS + 1]:
        while len(r) > width and not r[-1]:
            r = r[:-1]
        if len(r) != width:
            ragged.append({"row": i, "found": len(r), "expected": width})
        rows.append((r + [""] * width)[:max(width, len(r))])
        nums.append(i)
    return {"name": name, "kind": "table", "columns": header, "rows": rows, "row_numbers": nums, "ragged": ragged[:200], "notes": notes,
            "ragged_count": len(ragged), "truncated": len(raw) - 1 > MAX_ROWS}


def document(name, text):
    lines = [(i, l.strip()) for i, l in enumerate(text.splitlines(), 1) if l.strip()]
    return {"name": name, "kind": "document", "columns": ["text"], "rows": [[l] for _, l in lines[:MAX_ROWS]],
            "row_numbers": [i for i, _ in lines[:MAX_ROWS]], "ragged": [], "truncated": len(lines) > MAX_ROWS}


def read_csv(path, ext):
    text = decode(open(path, "rb").read())
    csv.field_size_limit(10_000_000)
    delim = "\t"
    if ext == "csv":
        first = next((l for l in text.splitlines() if l.strip()), "")
        m = re.match(r"(?i)sep=(.)$", first.strip())
        if m:
            delim, text = m[1], text.split("\n", 1)[1]
        else:
            some = [l for l in text.splitlines()[:40] if l.strip()]
            wide = lambda d: sorted(len(next(csv.reader([l], delimiter=d), [])) for l in some)
            delim = max(",;\t|", key=lambda d: (wide(d)[len(some) // 2] if some else 0, len(next(csv.reader([first], delimiter=d), []))))  # a title line has no commas
    rd = csv.reader(io.StringIO(text, newline=""), delimiter=delim)
    raw, start = [], 1
    for r in rd:
        raw.append((start, [c.strip() for c in r]))
        start = rd.line_num + 1
    return [table("csv", raw)]


LINKED = re.compile(r"""(?i)HYPERLINK\(\s*"([^"]+)\"""")


def read_xlsx(path):
    from openpyxl import load_workbook
    with zipfile.ZipFile(path) as z:
        sheets = [i for i in z.infolist() if i.filename.startswith("xl/worksheets/")]
        big = sum(i.file_size for i in sheets) > 40_000_000
        formulas = not big and any(re.search(rb"<f[ >]", z.read(i)) for i in sheets)
    with open(path, "rb") as f:  # an open file, because openpyxl refuses new workbooks that are called .xls
        data = io.BytesIO(f.read())
    wb = load_workbook(data, read_only=big, data_only=True)
    fx = load_workbook(io.BytesIO(data.getvalue()), data_only=False) if formulas else None
    out = []
    for ws in wb.worksheets:
        if big:
            ws.reset_dimensions()
            t = table(ws.title, [(i, [cell(v) for v in r]) for i, r in enumerate(ws.iter_rows(values_only=True), 1) if i <= MAX_ROWS + 50])
        else:
            f, raw, lost = fx[ws.title] if fx else None, [], 0
            for i, r in enumerate(ws.iter_rows(), 1):
                line = []
                for c in r:
                    v = cell(c.value)
                    if v and isinstance(c.value, (int, float)) and re.fullmatch(r"0{6,}", c.number_format or "") and len(v) < len(c.number_format):
                        v = v.zfill(len(c.number_format))  # shown as 0044..., stored as 44...
                    way = c.hyperlink.target if getattr(c, "hyperlink", None) and c.hyperlink.target else ""
                    if f is not None:
                        g = f.cell(c.row, c.column).value
                        if isinstance(g, str) and g.startswith("="):
                            m = LINKED.search(g)
                            way = way or (m[1] if m else "")
                            lost += not v and not way
                    if way and re.match(r"(?i)https?://", way) and way.rstrip("/").lower() not in v.lower():
                        v = (v + " " + way).strip()  # the address behind "click here"
                    line.append(v)
                raw.append((i, line))
            t = table(ws.title, raw)
            if lost:
                t.setdefault("notes", []).append("%d cell(s) hold a formula without a stored result and are empty here. Open the file in Excel, save it, and import it again." % lost)
        if t["columns"]:
            if ws.sheet_state != "visible":
                t.setdefault("notes", []).append("This sheet is hidden in Excel.")
            out.append(t)
    return out


class _Html(HTMLParser):
    """Tables of a web page. Portals often send such a page under the name .xls."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self.stack, self.now, self.skip = [], [], None, 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style"):
            self.skip += 1
        elif tag == "table":
            self.stack.append([])
            self.tables.append(self.stack[-1])
        elif tag == "tr" and self.stack:
            self.stack[-1].append([])
        elif tag in ("td", "th") and self.stack:
            if not self.stack[-1]:
                self.stack[-1].append([])
            n = a.get("colspan") or "1"
            self.now = [self.stack[-1][-1], "", min(int(n), 100) if n.isdigit() else 1]
        elif tag == "a" and self.now and re.match(r"(?i)https?://", a.get("href") or ""):
            self.now[1] += " " + a["href"] + " "
        elif tag == "br" and self.now:
            self.now[1] += "\n"

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
        elif tag in ("td", "th") and self.now:
            row, text, n = self.now
            row.extend([" ".join(text.split())] + [""] * (n - 1))
            self.now = None
        elif tag == "table" and self.stack:
            self.stack.pop()

    def handle_data(self, d):
        if self.now and not self.skip:
            self.now[1] += d


def _xml(data):
    import xml.etree.ElementTree as ET
    text = decode(data) if isinstance(data, bytes) else data  # the definition may be written in another encoding
    if re.search(r"(?i)<!\s*(ENTITY|DOCTYPE)", text) or re.search(r"(?i)encoding\s*=\s*[\"'](?!utf-|iso-8859|windows-|us-ascii)", text[:200]):
        raise ValueError("The file contains XML definitions that are not accepted.")
    return ET.fromstring(data)


def read_text_xls(data):
    """A file called .xls that is really a web table, an Excel 2003 XML file or plain text."""
    text = decode(data)
    if re.search(r"(?i)<table[\s>]", text) and "schemas-microsoft-com:office:spreadsheet" not in text[:3000].split("<Worksheet")[0].replace("xmlns:x=", "") or re.search(r"(?i)<html", text[:3000]):
        p = _Html()
        p.feed(text)
        out = [table("table %d" % n, list(enumerate(t, 1))) for n, t in enumerate(p.tables, 1) if t]
    elif "urn:schemas-microsoft-com:office:spreadsheet" in text:
        ns, out = "{urn:schemas-microsoft-com:office:spreadsheet}", []
        for w in _xml(data).iter(ns + "Worksheet"):
            raw = []
            for i, r in enumerate(w.iter(ns + "Row"), 1):
                line = []
                for c in r.iter(ns + "Cell"):
                    at = int(c.get(ns + "Index") or len(line) + 1)
                    d = c.find(ns + "Data")
                    way = c.get(ns + "HRef") or ""
                    v = "".join(d.itertext()).strip() if d is not None else ""
                    line += [""] * min(at - 1 - len(line), 1000) + [(v + " " + way).strip() if way and way not in v else v]
                raw.append((i, line))
            out.append(table(w.get(ns + "Name") or "sheet", raw))
    else:
        return None
    return [t for t in out if t["columns"]]


def read_ods(path):
    import zipfile as zf
    T, X = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}", "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
    O = "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}"
    with zf.ZipFile(path) as z:
        root = _xml(z.read("content.xml"))
    out = []
    for t in root.iter(T + "table"):
        raw, i = [], 0
        for r in t.iter(T + "table-row"):
            line = []
            for c in r:
                if c.tag not in (T + "table-cell", T + "covered-table-cell"):
                    continue
                v = "\n".join("".join(p.itertext()) for p in c.iter(X + "p")).strip()
                if c.get(O + "value-type") == "float":
                    v = cell(float(c.get(O + "value")))
                way = next((a.get("{http://www.w3.org/1999/xlink}href") or "" for a in c.iter(X + "a")), "")
                if way.lower().startswith("http") and way.rstrip("/").lower() not in v.lower():
                    v = (v + " " + way).strip()
                n = int(c.get(T + "number-columns-repeated") or 1)
                line += [v] * (min(n, 200) if v else min(n, 200 - len(line)) if len(line) < 200 else 0)
            n = int(r.get(T + "number-rows-repeated") or 1)
            for k in range(min(n, 1000) if any(line) else 1):
                raw.append((i + k + 1, list(line)))
            i += n
        x = table(t.get(T + "name") or "sheet", raw)
        if x["columns"]:
            out.append(x)
    return out


def read_xls(path):
    import xlrd
    try:
        wb = xlrd.open_workbook(path)
    except xlrd.XLRDError as e:
        raise ValueError("The file has a password. Open it in Excel, remove the password and save it as .xlsx." if "ncrypt" in str(e) or "assword" in str(e) else "The old Excel file cannot be read (%s). Open it in Excel and save it as .xlsx." % e)
    out = []
    for ws in wb.sheets():
        raw = []
        for i in range(ws.nrows):
            r = []
            for c in ws.row(i):
                r.append(cell(xlrd.xldate_as_datetime(c.value, wb.datemode)) if c.ctype == xlrd.XL_CELL_DATE and c.value >= 1
                         else "" if c.ctype == xlrd.XL_CELL_ERROR else cell(c.value))
            raw.append((i + 1, r))
        for (y, x), link in getattr(ws, "hyperlink_map", {}).items():
            if y < len(raw) and x < len(raw[y][1]) and re.match(r"(?i)https?://", link.url_or_path or "" if isinstance(link.url_or_path, str) else "") and link.url_or_path.lower() not in raw[y][1][x].lower():
                raw[y][1][x] = (raw[y][1][x] + " " + link.url_or_path).strip()
        t = table(ws.name, raw)
        if t["columns"]:
            out.append(t)
    return out


def flatten(o, pre=""):
    out = {}
    for k, v in o.items():
        if isinstance(v, dict):
            out.update(flatten(v, pre + k + "."))
        else:
            out[pre + k] = json.dumps(v, ensure_ascii=False) if isinstance(v, list) else cell(v)
    return out


def objects_table(name, objs):
    objs = [flatten(o) for o in objs]
    cols = list(dict.fromkeys(k for o in objs for k in o))
    return {"name": name, "kind": "table", "columns": cols, "rows": [[o.get(c, "") for c in cols] for o in objs[:MAX_ROWS]],
            "row_numbers": list(range(1, min(len(objs), MAX_ROWS) + 1)), "ragged": [], "truncated": len(objs) > MAX_ROWS}


def read_json(path):
    text = decode(open(path, "rb").read())
    try:
        d = json.loads(text)
    except ValueError:
        try:
            d = [json.loads(l) for l in text.splitlines() if l.strip()]
        except ValueError as e:
            raise ValueError("The file is not valid JSON: %s" % e)
    if isinstance(d, list) and d and all(isinstance(x, dict) for x in d):
        return [objects_table("json", d)]
    if isinstance(d, dict):
        lists = {k: v for k, v in d.items() if isinstance(v, list) and v and all(isinstance(x, dict) for x in v)}
        return [objects_table(k, v) for k, v in lists.items()] or [objects_table("json", [d])]
    return [document("json", "\n".join(cell(x) for x in d) if isinstance(d, list) else cell(d))]


def read_pdf(path):
    from pypdf import PdfReader
    pdf = PdfReader(path)
    if pdf.is_encrypted and not pdf.decrypt(""):
        raise ValueError("The PDF is password protected.")
    out = [document("page %d" % i, p.extract_text() or "") for i, p in enumerate(pdf.pages, 1)]
    out = [d for d in out if d["rows"]]
    if not out:
        raise ValueError("The PDF has no text layer (it is a scan). Import the pages as images to use OCR.")
    return out


def read_image(path):
    try:
        import numpy as np
        from PIL import Image
        from rapidocr import RapidOCR
    except ImportError:
        raise RuntimeError("OCR is not installed. Open Setup and install it to read text in images.")
    import logging
    logging.disable(logging.CRITICAL)
    Image.MAX_IMAGE_PIXELS = 120_000_000
    img = Image.open(path).convert("RGB")
    ocr, lines, step = RapidOCR(), [], 1400
    for top in range(0, min(img.height, step * 5), step):
        tile = img.crop((0, max(0, top - 40), img.width, min(img.height, top + step)))
        res = ocr(np.asarray(tile)[:, :, ::-1].copy())
        for t in res.txts or ():
            if t.strip() and t not in lines[-6:]:
                lines.append(t)
    return [document("ocr", "\n".join(lines))]


def read(path, ext):
    head = open(path, "rb").read(4096)
    if ext in ("xls", "xlsx", "ods", "xlsm"):  # the content decides, not the name
        if head[:4] == b"PK\x03\x04":
            return read_ods(path) if b"opendocument.spreadsheet" in head[:200] else read_xlsx(path)
        if head[:4] == b"\xd0\xcf\x11\xe0":
            return read_xls(path)
        found = read_text_xls(open(path, "rb").read())
        return found if found is not None else read_csv(path, "csv")
    if ext in ("csv", "tsv"):
        return read_csv(path, ext)
    if ext == "txt":
        return [document("text", decode(open(path, "rb").read()))]
    fn = {"xlsx": read_xlsx, "xls": read_xls, "json": read_json, "pdf": read_pdf}.get(ext, read_image)
    return fn(path)


def main():
    path, ext, out = sys.argv[1:4]
    try:
        res = {"ok": True, "tables": read(path, ext)}
    except ImportError as e:
        res = {"ok": False, "error": "%s files need a component that is not installed yet (%s). Open Setup and install it." % (ext.upper(), e.name)}
    except Exception as e:
        res = {"ok": False, "error": "%s" % (e or type(e).__name__)}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)


if __name__ == "__main__":
    main()
