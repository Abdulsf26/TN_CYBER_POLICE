"""UPLOADED DATA VALIDATOR: compare what arrived with the layout the analyst expected, and raise a clear error if it differs."""
import re
import unicodedata
from functools import lru_cache
from datetime import datetime, timedelta

TEMPLATES = {
    "any": {"label": "Any layout", "columns": {}},
    "cdr": {"label": "Call records (CDR)", "columns": {
        "calling_number": ("phone", ["a_party", "a_number", "caller", "calling_no", "msisdn_a", "from_number"]),
        "called_number": ("phone", ["b_party", "b_number", "callee", "called_no", "msisdn_b", "to_number"]),
        "call_datetime": ("date", ["date_time", "call_date", "start_time", "timestamp", "datetime"]),
        "duration_sec": ("number", ["duration", "call_duration", "duration_seconds", "dur"])}},
    "upi": {"label": "UPI transactions", "columns": {
        "txn_datetime": ("date", ["date", "txn_date", "transaction_date", "timestamp", "date_time"]),
        "utr": ("text", ["rrn", "utr_no", "reference", "txn_id", "transaction_id", "ref_no"]),
        "sender_upi": ("upi", ["payer_vpa", "from_upi", "payer", "sender", "sender_vpa"]),
        "receiver_upi": ("upi", ["payee_vpa", "to_upi", "payee", "receiver", "receiver_vpa"]),
        "amount": ("number", ["amt", "amount_inr", "txn_amount", "value"])}},
    "bank": {"label": "Bank statement", "columns": {
        "date": ("date", ["txn_date", "transaction_date", "value_date", "posting_date"]),
        "description": ("text", ["narration", "particulars", "details", "remarks"]),
        "debit": ("number", ["withdrawal", "dr", "debit_amount", "withdrawal_amt"]),
        "credit": ("number", ["deposit", "cr", "credit_amount", "deposit_amt"]),
        "balance": ("number", ["closing_balance", "running_balance", "bal"])}},
    "ipdr": {"label": "Internet records (IPDR)", "columns": {
        "msisdn": ("phone", ["mobile", "phone", "subscriber", "number"]),
        "source_ip": ("ip", ["src_ip", "private_ip", "ip", "public_ip"]),
        "destination_ip": ("ip", ["dst_ip", "dest_ip", "server_ip"]),
        "start_time": ("date", ["session_start", "start_datetime", "timestamp"])}},
    "complaints": {"label": "Complaints", "columns": {
        "complaint_id": ("text", ["id", "complaint_no", "ack_no", "acknowledgement_no", "case_no"]),
        "date": ("date", ["complaint_date", "reported_on", "created", "incident_date"]),
        "description": ("text", ["details", "narrative", "complaint", "statement", "remarks"])}},
    "ncrp": {"label": "NCRP daily complaints", "columns": {
        "acknowledgement_no": ("text", ["number", "complaint_number", "ack_no", "acknowledgement_number", "acknowledgment_no", "acknowledgment_number", "complaint_id", "complaint_no", "ncrp_ack_no", "ncrp_id", "புகார்_எண்", "ஒப்புகை_எண்", "மனு_எண்", "शिकायत_संख्या", "शिकायत_क्रमांक", "पावती_संख्या", "ack", "ack_number", "acknowledgement", "acknowledgement_id", "complaint_number", "complaint_ref_no", "ncrp_no", "ncrp_number", "ncrp_complaint_no", "petition_no", "csr_no", "case_no", "ticket_no", "reference_no"]),
        "complaint_date": ("date", ["date", "date_of_complaint", "reported_on", "complaint_date_time", "incident_date", "complaint_dt", "dt", "தேதி", "புகார்_தேதி", "நாள்", "तारीख", "दिनांक", "शिकायत_तिथि", "शिकायत_दिनांक", "date_time", "datetime", "registered_on", "registration_date", "created_on", "received_on", "date_of_registration", "complaint_incident_date", "incident_date_time", "date_of_incident"]),
        "crime_additional_information": ("text", ["what_was_reported", "crime_additional_info", "crime_additional_information_", "additional_information", "additional_info", "crime_description", "crime_details", "narrative", "description", "crime_aditional_info", "crimeaditionalinfo", "crime_additional_information_text", "complaint_details", "complaint_description", "complaint_text", "complaint", "details", "details_of_complaint", "brief_facts", "brief_description", "brief", "facts", "facts_of_the_case", "gist", "gist_of_complaint", "statement", "remarks", "modus_operandi", "mo", "incident_details", "incident_description", "crime_info", "content", "message", "புகார்_விவரம்", "விவரம்", "புகார்", "சம்பவ_விவரம்", "शिकायत_विवरण", "शिकायत_का_विवरण", "विवरण", "घटना_का_विवरण", "शिकायत"])},
        "optional": ["category", "sub_category", "suspect_name", "suspect_mobile", "suspect_mobile_no", "suspect_phone", "suspect_email", "suspect_url", "suspect_website", "suspect_upi", "suspect_upi_id",
                     "suspect_bank_account", "suspect_account_no", "suspect_ifsc", "suspect_social_media", "suspect_social_media_id", "suspect_id", "state", "district", "police_station", "status",
                     "amount_lost", "fraud_amount", "amount", "complainant_name", "complainant_mobile", "victim_name", "platform", "websites", "case"]},
    "custom": {"label": "Custom columns", "columns": {}},
}
DATE_FORMATS = ["%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d.%m.%Y", "%d-%b-%Y", "%d %b %Y", "%d-%b-%y", "%d/%m/%y", "%d-%m-%y", "%Y%m%d", "%b %d, %Y", "%d %B %Y", "%B %d, %Y", "%d-%B-%Y", "%d/%b/%Y", "%d %b %y", "%m/%d/%Y"]  # month first only when nothing else fits
TIME_FORMATS = ["", " %H:%M:%S", " %H:%M", " %I:%M %p", " %I:%M:%S %p", " %H:%M:%S.%f"]


SHAPES = [(d, "%b" in d.lower(), {c: d.count(c) for c in "-/.," if c in d}) for d in DATE_FORMATS]


@lru_cache(20000)
def parse_date(s):
    """Most cells are no date at all, so what a format cannot do without (its signs, a month in letters, a colon) is looked at before the slow reading."""
    if len(s) > 200:
        return None
    s = re.sub(r"\s+", " ", s.strip())
    if len(s) > 60 or not re.search(r"\d", s):
        return None
    s = re.sub(r"^(\d{4}-\d\d-\d\d)T", r"\1 ", s)
    s = re.sub(r"(:\d\d(?:\.\d+)?) ?(?:Z|[+-]\d\d:?\d\d)$", r"\1", s)  # a time zone only stands behind a time; "-2026" is a year
    m = re.fullmatch(r"([34567]\d{4})(\.\d+)?", s)
    if m:  # Excel's own day number, when the cell lost its date format (1982 to 2119)
        return datetime(1899, 12, 30) + timedelta(days=round(float(s) * 86400) / 86400)
    times = TIME_FORMATS[1:] if ":" in s else TIME_FORMATS[:1]
    letters = any(c.isalpha() for c in s)
    for d, month, signs in SHAPES:
        if month and not letters or any(s.count(c) < n for c, n in signs.items()):
            continue
        for t in times:
            if letters and not month and "%p" not in t:
                continue
            try:
                return datetime.strptime(s, d + t)
            except ValueError:
                pass
    return None


def is_number(s):
    s = re.sub(r"(?i)^(?:₹|rs\.?|inr)\s*|\s*(?:/-|dr|cr)$|[,\s]", "", s)
    return bool(re.fullmatch(r"-?\d+(?:\.\d+)?", s)) or bool(re.fullmatch(r"\d+:\d\d(?::\d\d)?", s))


def is_ip(s):
    import ipaddress
    try:
        ipaddress.ip_address(s.strip())
        return True
    except ValueError:
        return False


VALID = {
    "date": lambda s: parse_date(s) is not None,
    "number": is_number,
    "phone": lambda s: bool(re.fullmatch(r"\+?[\d\s()-]{3,20}", s)) or bool(re.fullmatch(r"[A-Z]{2}-?[A-Z0-9]{3,9}(?:-[A-Z])?", s)),
    "upi": lambda s: bool(re.fullmatch(r"[\w.+-]{2,}@[A-Za-z0-9]{2,}", s.strip())),
    "ip": is_ip, "text": lambda s: True,
}


def nearest(name, columns):
    """A heading with a typing error: 'Acknowlegement No', 'Crime Addl. Information'."""
    from difflib import SequenceMatcher
    best = max(((SequenceMatcher(None, name, c).ratio(), i) for i, c in enumerate(columns) if len(c) > 5), default=(0, None))
    return best[1] if best[0] >= .84 else None


def norm(c):
    c = unicodedata.normalize("NFC", c.lower())
    return re.sub(r"_+", "_", "".join(x if unicodedata.category(x)[0] in "LMN" else "_" for x in c)).strip("_")


def validate(tables, template, custom=None):
    """Return {ok, errors, warnings, tables:[...]}. Errors stop the import; warnings are kept with the source."""
    errors, warnings, summary = [], [], []
    if template not in TEMPLATES:
        raise ValueError("Unknown layout")
    expected = TEMPLATES[template]["columns"]
    if template == "custom":
        expected = {norm(c): ("text", []) for c in (custom or []) if norm(c)}
        if not expected:
            errors.append({"code": "NO_COLUMNS_GIVEN", "message": "Enter the column names you expect."})
    tabs = [t for t in tables if t["columns"]]
    if not tabs or not any(t["rows"] for t in tabs):
        errors.append({"code": "NO_DATA", "message": "The file was read but contains no data rows."})
    for t in tabs:
        where, cols = t["name"], t["columns"]
        info = {"table": where, "columns": cols, "rows": len(t["rows"]), "mapping": {}}
        summary.append(info)
        if t.get("truncated"):
            warnings.append({"code": "TRUNCATED", "message": "%s: only the first %d rows were imported." % (where, len(t["rows"]))})
        if t["kind"] == "document":
            if expected:
                errors.append({"code": "NOT_A_TABLE", "message": "%s is free text, but the '%s' layout needs columns. Choose 'Any layout'." % (where, TEMPLATES[template]["label"])})
            continue
        n = [norm(c) for c in cols]
        dup = sorted({c for c in n if c and n.count(c) > 1})
        if dup:
            errors.append({"code": "DUPLICATE_COLUMNS", "message": "%s: column name used more than once: %s" % (where, ", ".join(dup))})
        blank = [str(i + 1) for i, c in enumerate(n) if not c]
        if blank:
            warnings.append({"code": "BLANK_HEADER", "message": "%s: column %s has no name." % (where, ", ".join(blank))})
        if t.get("ragged"):
            ex = t["ragged"][0]
            warnings.append({"code": "ROW_WIDTH", "message": "%s: %d row(s) do not have %d cells. First: row %d has %d." % (
                where, t.get("ragged_count", len(t["ragged"])), ex["expected"], ex["row"], ex["found"])})
        sci = [(t["row_numbers"][i], cols[j] if j < len(cols) else j + 1) for i, r in enumerate(t["rows"]) for j, v in enumerate(r)
               if "E+" in v.upper() and re.fullmatch(r"(?i)\d(?:\.\d+)?E\+\d{2}", v)]
        if sci:
            warnings.append({"code": "DIGITS_LOST", "message": "%s: %d cell(s) hold rounded numbers such as 9.87E+09 (row %d, %s). Excel has already lost the real digits; ask for the original export." % (
                where, len(sci), *sci[0])})
        for note in t.get("notes", []):
            warnings.append({"code": "READ_AS", "message": "%s: %s" % (where, note)})
        if template == "any":  # a complaint sheet is recognised by its headings, also when no layout was chosen
            seen = {col: next((cols[n.index(x)] for x in [col] + alias if x in n), None) for col, (typ, alias) in TEMPLATES["ncrp"]["columns"].items()}
            if seen.get("acknowledgement_no") and seen.get("crime_additional_information"):
                info["mapping"] = {k: v for k, v in seen.items() if v}
        missing, loose = [], template == "ncrp"
        for col, (typ, alias) in expected.items():
            hit = next((i for i, c in enumerate(n) if c == col), None)
            if hit is None:
                hit = next((n.index(a) for a in alias if a in n), None)
            if hit is None and loose:
                hit = next((i for i in (nearest(x, n) for x in [col] + alias) if i is not None and cols[i] not in info["mapping"].values()), None)
            if hit is None and loose and col == "crime_additional_information":  # the column with the longest text tells the story
                long = [(sum(len(r[i]) for r in t["rows"][:300]) / max(1, min(300, len(t["rows"]))), i) for i in range(len(cols)) if cols[i] not in info["mapping"].values()]
                hit = max(long)[1] if long and max(long)[0] >= 60 else None
                if hit is not None:
                    warnings.append({"code": "GUESSED_COLUMN", "message": "%s: no column is called '%s', so '%s' was read as the narrative, because it has the longest text." % (where, col, cols[hit])})
            if hit is None:
                missing.append(col)
            else:
                info["mapping"][col] = cols[hit]
                vals = [(t["row_numbers"][i], r[hit]) for i, r in enumerate(t["rows"]) if r[hit]]
                bad = [(i, v) for i, v in vals if not VALID[typ](v)]
                if bad:
                    msg = "%s: %d of %d values in '%s' are not a valid %s. First: row %d, %r." % (
                        where, len(bad), len(vals), cols[hit], typ, bad[0][0], bad[0][1][:60])
                    (errors if len(bad) * 2 > len(vals) and not loose else warnings).append({"code": "WRONG_TYPE", "message": msg})
        if missing and loose:
            warnings.append({"code": "COLUMNS_MISSING", "message": "%s: not in this sheet: %s. %s" % (where, ", ".join(missing), "The whole row is used as the narrative." if "crime_additional_information" in missing else "The row number is used instead." if "acknowledgement_no" in missing else "")})
        elif missing:
            errors.append({"code": "COLUMNS_DONT_MATCH", "message": "%s: columns do not match the '%s' layout. Missing: %s. Found: %s." % (
                where, TEMPLATES[template]["label"], ", ".join(missing), ", ".join(c or "(blank)" for c in cols))})
        if expected:
            used = set(info["mapping"].values())
            extra = [c for c in cols if c and c not in used and norm(c) not in TEMPLATES[template].get("optional", [])]
            if extra and not missing:
                warnings.append({"code": "EXTRA_COLUMNS", "message": "%s: extra columns kept: %s" % (where, ", ".join(extra))})
    return {"ok": not errors, "layout": template, "errors": errors, "warnings": warnings, "tables": summary}
