"""DEFAULT FILE CHECKS: extension, magic bytes, hashing, malware indicators, container safety.

These are indicators, not an antivirus. If ClamAV's `clamscan` is installed it is run as well.
"""
import hashlib
import re
import shutil
import subprocess
import zipfile
import zlib

from . import config

TYPES = {  # extension -> family
    "csv": "text", "tsv": "text", "txt": "text", "json": "text",
    "xlsx": "zip", "xls": "ole", "ods": "zip", "xlsm": "zip", "pdf": "pdf", "png": "png", "jpg": "jpeg", "jpeg": "jpeg", "webp": "webp",
}
EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$" + b"EICAR-STANDARD-" + b"ANTIVIRUS-TEST-FILE"  # split so AV ignores this source
DDE = re.compile(rb"""(?im)(?:^|[,;\t"])\s*[=+@-]\s*(?:cmd|powershell|mshta|rundll32|regsvr32|wscript|cscript)\s*\|""")
WEBFN = re.compile(rb"(?i)=\s*(?:WEBSERVICE|IMPORTXML|IMPORTDATA)\s*\(")


def family(head):
    if head[:2] == b"MZ" and b"\x00" in head:
        return "windows program"
    if head[:4] == b"\x7fELF":
        return "linux program"
    if head[:4] in (b"\xca\xfe\xba\xbe", b"\xcf\xfa\xed\xfe", b"\xfe\xed\xfa\xcf"):
        return "macos/java program"
    if head[:2] == b"#!":
        return "script"
    if head[:4] in (b"PK\x03\x04", b"PK\x05\x06"):
        return "zip"
    if head[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        return "ole"
    if b"%PDF-" in head[:1024]:
        return "pdf"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if head[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[:4] == b"Rar!" or head[:6] == b"7z\xbc\xaf\x27\x1c" or head[:2] == b"\x1f\x8b":
        return "archive"
    if head[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return "text"
    if b"\x00" in head:
        return "unknown binary"
    return "text"


def known_bad():
    p = config.DATA / "known_bad_sha256.txt"
    if not p.exists():
        return set()
    return set(re.findall(r"\b[a-f0-9]{64}\b", p.read_text(errors="ignore").lower()))


def _pdf_streams(data, budget=60 * 1024 * 1024):
    """Inflate PDF streams so scripts hidden in compressed objects are visible."""
    out = []
    for m in re.finditer(rb"stream\r?\n", data):
        try:
            d = zlib.decompressobj().decompress(data[m.end():], 4 * 1024 * 1024)
        except zlib.error:
            continue
        out.append(d)
        budget -= len(d)
        if budget < 0:
            break
    return b"\n".join(out)


def _malware(data, fam, path):
    """Return a list of findings that must stop the file."""
    bad = []
    if EICAR in data[:4096]:
        bad.append("EICAR antivirus test signature")
    if fam == "zip":
        try:
            z = zipfile.ZipFile(path)
            infos = z.infolist()
        except zipfile.BadZipFile:
            return ["The Office container is damaged or not a real workbook"]
        total = sum(i.file_size for i in infos)
        packed = max(1, sum(i.compress_size for i in infos))
        if total > 500 * 1024 * 1024 or len(infos) > 5000 or (total > 20 * 1024 * 1024 and total / packed > 200):
            return ["Decompression bomb: %d MB hidden in %d KB" % (total >> 20, packed >> 10)]
        names = [i.filename for i in infos]
        if any(n.startswith(("/", "\\")) or ".." in re.split(r"[\\/]", n) for n in names):
            bad.append("Path traversal inside the container")
        if not any(n == "xl/workbook.xml" for n in names) and not ("content.xml" in names and b"opendocument.spreadsheet" in data[:200]):
            bad.append("This is a zip archive, not an Excel workbook")
        if any(i.flag_bits & 1 for i in infos):
            bad.append("Encrypted entries cannot be inspected")
        low = [n.lower() for n in names]
        if any("vbaproject.bin" in n for n in low):
            bad.append("VBA macro project. Solution: open it in Excel and save it as .xlsx, that leaves the macros out")
        if any("activex" in n or "/embeddings/" in n for n in low):
            bad.append("Embedded OLE or ActiveX object")
        if any("externallinks/" in n for n in low) and not bad:
            links = b"".join(z.read(n) for n in names if "externallinks/" in n.lower() and n.endswith(".xml"))
            if b"ddeLink" in links:
                bad.append("DDE link that can start programs")
    elif fam == "ole":
        if b"_\x00V\x00B\x00A\x00_\x00P\x00R\x00O\x00J\x00E\x00C\x00T" in data or b"V\x00B\x00A\x00" in data:
            bad.append("VBA macro project. Solution: open it in Excel and save it as .xlsx, that leaves the macros out")
        if b"E\x00n\x00c\x00r\x00y\x00p\x00t\x00e\x00d\x00P\x00a\x00c\x00k\x00a\x00g\x00e" in data:
            bad.append("Password-protected workbook cannot be inspected. Solution: open it in Excel, remove the password, save it again")
    elif fam == "pdf":
        body = data + _pdf_streams(data)
        body = re.sub(rb"#([0-9A-Fa-f]{2})", lambda m: bytes([int(m[1], 16)]), body)
        for tag, label in ((rb"/JavaScript\b|/JS\b", "JavaScript"), (rb"/Launch\b", "launch action"),
                           (rb"/EmbeddedFile\b", "embedded file"), (rb"/XFA\b", "XFA form")):
            if re.search(tag, body):
                bad.append("PDF contains " + label)
    elif fam == "text":
        if DDE.search(data):
            bad.append("Spreadsheet formula that starts a program (DDE)")
        if WEBFN.search(data):
            bad.append("Formula that sends data to the internet")
    if fam in ("png", "jpeg", "webp") and re.search(rb"MZ.{58,1024}?PE\x00\x00", data, re.S):
        bad.append("Program hidden inside the image")
    return bad


def _clamav(path):
    exe = shutil.which("clamscan")
    if not exe:
        return "info", "ClamAV is not installed; only the built-in indicators ran"
    try:
        r = subprocess.run([exe, "--no-summary", str(path)], capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        return "warn", "ClamAV did not finish in 3 minutes"
    if r.returncode == 1:
        return "fail", r.stdout.strip().rsplit(":", 1)[-1].strip()
    return ("pass", "No threat found") if r.returncode == 0 else ("warn", "ClamAV could not scan: " + r.stderr[:200])


def run_checks(path, name, duplicate_of=None):
    """Return (accepted, checks, sha256). `path` is the staged upload, `name` the claimed file name."""
    data = path.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    md5 = hashlib.md5(data, usedforsecurity=False).hexdigest()
    out = []

    def add(check, result, detail):
        out.append({"check": check, "result": result, "detail": detail})

    size_ok = 0 < len(data) <= config.MAX_UPLOAD
    add("Size", "pass" if size_ok else "fail",
        "File is empty" if not data else "%s bytes" % format(len(data), ",") if size_ok else "Larger than 50 MB")
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    add("Extension", "pass" if ext in TYPES else "fail",
        "." + ext if ext in TYPES else "%s is not accepted.%s Allowed: %s" % ("." + ext if ext else "No extension", " Open it in Excel and save it as .xlsx." if ext == "xlsb" else " Open it and save it as .xlsx." if ext in ("numbers", "et") else "", ", ".join(sorted(TYPES))))
    parts = name.lower().split(".")
    if len(parts) > 2 and parts[-2] in ("exe", "scr", "js", "vbs", "bat", "cmd", "ps1", "lnk", "hta", "msi", "apk"):
        add("Double extension", "fail", "The name hides a program type: " + name)
    fam = family(data[:4096])
    want = TYPES.get(ext)
    sheet = ext in ("xls", "xlsx") and fam in ("zip", "ole", "text")  # portals send web tables and new workbooks under the name .xls
    if want:
        add("Magic bytes", "pass" if fam == want else "warn" if sheet else "fail",
            "Content is %s, as .%s should be" % (fam, ext) if fam == want else "Named .%s but the content is: %s. It is read as what it is" % (ext, fam) if sheet else "Named .%s but the content is: %s" % (ext, fam))
    add("SHA-256", "pass", sha)
    add("MD5", "info", md5 + " (for matching older lists only)")
    add("Known-bad hash list", "fail" if sha in known_bad() else "pass" if known_bad() else "info",
        "On the known-bad list" if sha in known_bad() else "Not listed" if known_bad() else "No list loaded (data/known_bad_sha256.txt)")
    bad = _malware(data, fam, path)
    add("Malware indicators", "fail" if bad else "pass", "; ".join(bad) or "None found")
    add("ClamAV", *_clamav(path))
    if duplicate_of:
        add("Duplicate", "warn", "Same content as " + duplicate_of)
    return not any(c["result"] == "fail" for c in out), out, sha
