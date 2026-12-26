"""FIRST LAYER: rules for known formats (.com, @, https://, @okaxis and many more), written beforehand.

Checksums decide where a format has one (Aadhaar, cards, IMEI, GSTIN, Bitcoin). Ambiguous digit runs are settled by the
nearest keyword before the number, then by the column name. Ideas follow Microsoft Presidio (pattern + checksum +
context) and iocextract (defanged indicators); the code here is original.
"""
import hashlib
import ipaddress
import re
import unicodedata
from decimal import Decimal
from pathlib import Path

UPI_HANDLES = set("""okaxis okbizaxis okhdfcbank okicici oksbi ybl ibl axl paytm ptyes ptaxis pthdfc ptsbi upi apl yapl rapl
waaxis wahdfcbank waicici wasbi axisb yescred cqaxis fam yesfam fvaxis idfcbank fkaxis superyes freoicici gsaxis yesg hfaxis inhdfc
jio jpyes jupiteraxis goaxb kphdfc kbaxis lxaxis ikwik mbk mbkns mvhdfc mlyes naviaxis nyes nvdcb oneyes yespop rpaxis rfunity
rmrbl pnyes seyes pingpay tlaxis shriramhdfcbank slc sliceaxis smyes sfunity tapicici tnaxis timecosmos ztrbl abcdicici abfspay bpunity
yescurie jarunity icici axisbank hdfcbank hdfc sbi kotak pnb barodampay unionbank ubi uboi cnrb indus indie idbi rbl pz fbl federal aubank
airtel freecharge postbank csbpay dbs hsbc sc citi kbl kvb iob indianbank mahb uco yesbank yespay niyoicici dlb equitas ezeepay""".split())
TLDS = set("""com org net info biz in co io ai app dev me tv cc xyz top site online store shop club live vip win icu work link click
buzz fun space website tech pro mobi name asia us uk eu de fr nl ru cn jp kr sg my id ph th vn pk bd lk np ae sa ir tr ua pl es it pt br
mx ar cl za ng ke eg gh au nz ca ch at be se no fi dk ie gr cz ro hu bg gov edu mil int ac bank insure loan finance money credit cash
fund exchange market markets trade trading investments support help services solutions digital network cloud host agency group world
today news blog page web wiki email chat games game bet casino poker download zip mov cfd sbs rest quest lol monster cyou bond
bar ink one gg ly to sh la ws st su tk ml ga cf gq pw onion test example loans capital claims refund tax gold forex creditcard cards run fyi
vote support care center report shopping sale deals gift gifts promo events tickets travel holiday jobs career careers work academy school
college university law legal clinic health hospital doctor doc delivery express parcel cab taxi video tube pics photos social community
chat dating love sexy adult porn sex xxx cam bingo football cricket racing play fan fans studio systems software technology tools solar energy
estate property house homes land rent build company business enterprises industries ventures partners holdings international limited ltd inc llc
gmbh cat ist pet dog moda fashion style clothing shoes jewelry diamonds coffee food pizza pub wine beer beauty skin hair makeup autos cars
bike motorcycles repair cheap discount bargains directory guide how reviews rip rocks ninja guru expert consulting media press marketing
band audio stream hosting domains codes engineer engineering direct life best global earth zone place city plus vegas tokyo nyc london berlin
paris quebec moscow asia africa cyou mom dad lat ceo pics makeup onl xin gay inc coupons kim red blue black green pink cool surf tattoo
army navy foundation charity church bible faith sarl srl cc bz vc ai pm re tf wf yt mq nc pf as cx nf nu sc sx ag hn lc mn sr gs ms vg io ac""".split())
ALL_TLDS = TLDS | set((Path(__file__).parent / "defaults" / "tlds.txt").read_text(encoding="utf-8").split())
FILES = set("pdf jpg jpeg png gif bmp webp doc docx xls xlsx csv txt ppt pptx mp3 mp4 wav avi mkv rar exe apk html htm php js css json xml zip mov py sh md".split())
SENTENCE = set("in it is me no so to at be my as us do am he we on or by an if go of the and but then now how all one here call new day day today man men red say see are".split())
MULTI = {"co", "com", "net", "org", "gov", "ac", "edu", "nic", "ind", "firm", "gen", "res"}
WEBMAIL = {"gmail", "yahoo", "outlook", "hotmail", "rediffmail", "protonmail", "icloud"}
STATES = set("AN AP AR AS BH BR CG CH DD DL DN GA GJ HP HR JH JK KA KL LA LD MH ML MN MP MZ NL OD OR PB PY RJ SK TN TR TS TG UK UP WB".split())
SOCIAL = {"t.me": "telegram", "telegram.me": "telegram", "instagram.com": "instagram", "facebook.com": "facebook", "fb.com": "facebook",
          "x.com": "x", "twitter.com": "x", "youtube.com": "youtube", "linkedin.com": "linkedin", "threads.net": "threads"}

# keyword -> what a digit run after it means
CONTEXT = [
    ("aadhaar", r"aadha+r|adhaar|uidai|uid no|आधार|ஆதார்"),
    ("account", r"account|a/c|acct|acc\b|acc[_ ]?no|beneficiary[_ ]?no|khata|खाता|खाते|अकाउंट|கணக்கு|அக்கவுண்ட்"),
    ("utr", r"utr|rrn|ref\b|reference|txn|transaction|ref[_ ]?no|arn\b|यूटीआर|लेनदेन|பரிவர்த்தனை|யூடிஆர்"),
    ("imei", r"imei"),
    ("card", r"card|visa|rupay|mastercard|\bcc\b"),
    ("phone", r"phone|mobile|\bmob\b|call|contact|whats ?app|msisdn|tel\b|party|sms|dial|helpline|imsi_phone|cell\b|\bph\b|मोबाइल|मोबाईल|फोन|फ़ोन|कॉल|नंबर|व्हाट्सएप|மொபைல்|கைபேசி|தொலைபேசி|அலைபேசி|போன்|அழை|வாட்ஸ்அப்"),
    ("pincode", r"pin ?code|postal|\bzip\b|pincode"),
    ("passport", r"passport"),
    ("amount", r"\bamount|\bamt\b|balance|debit|credit|\brs\b\.?|\binr|₹|\bprice|deposit|withdrawal|\bfees?\b|rupees|रुपये|रुपए|रुपया|राशि|ரூபாய்|ரூ\.|தொகை"),
    ("duration", r"duration|seconds|\bsec\b|minutes"),
]
CONTEXT = [(k, re.compile(p, re.I)) for k, p in CONTEXT]
PLATFORM = re.compile(r"(?i)\b(telegram|instagram|insta|facebook|fb|twitter|youtube|linkedin|threads|snapchat)\b")
HANDLE_AFTER = re.compile(r"(?i)\b(telegram|instagram|insta|facebook|snapchat)\s+(?:id|handle|user ?name|channel)\s*(?:is|:|-)?\s*@?([a-z0-9][\w.]{3,31})\b")
NOT_HANDLE = set("named called where which that this and the for from with through link number group channel page profile who they was were have has sent asked told said contacted".split())
PLATFORM_NAME = {"insta": "instagram", "fb": "facebook", "twitter": "x"}
MINE = re.compile(r"(?i)\b(?:my|our)\s+(?:[a-z]+[ -]){0,3}(?:is|was|no\.?|number|id|account|a/c)?\s*[:-]?\s*$")
MINE_HEADER = re.compile(r"(?i)complainant|victim|applicant")
SUSPECT_HEADER = re.compile(r"(?i)suspect|accused|fraudster|beneficiary")
# columns whose content is descriptive on purpose: nothing for the model to find there
PLAIN_HEADER = re.compile(r"(?i)^(?:s ?no|sl ?no|serial|sr|index|_?id|.*_id|.*(?:complaint|case|ack|fir).*(?:id|no|number)|status|type|mode|call_?type|direction|gender|age|currency|category|state|district|city|country|branch|bank|bank_name|tower|cell_?id|lac|operator|circle|priority|remarks_code)$")
NAME_HEADER = re.compile(r"(?i)(?:^|_|\s)(?:name|victim|suspect|holder|accused|complainant)(?:$|_|\s)")

VD = [[0,1,2,3,4,5,6,7,8,9],[1,2,3,4,0,6,7,8,9,5],[2,3,4,0,1,7,8,9,5,6],[3,4,0,1,2,8,9,5,6,7],[4,0,1,2,3,9,5,6,7,8],
      [5,9,8,7,6,0,4,3,2,1],[6,5,9,8,7,1,0,4,3,2],[7,6,5,9,8,2,1,0,4,3],[8,7,6,5,9,3,2,1,0,4],[9,8,7,6,5,4,3,2,1,0]]
VP = [[0,1,2,3,4,5,6,7,8,9],[1,5,7,6,2,8,3,0,9,4],[5,8,0,3,7,9,6,1,4,2],[8,9,1,6,0,4,3,5,2,7],[9,4,5,3,1,2,6,8,7,0],
      [4,2,8,6,5,7,3,9,0,1],[2,7,9,3,8,0,6,4,1,5],[7,0,4,6,9,1,3,2,5,8]]


def verhoeff(s):
    c = 0
    for i, ch in enumerate(reversed(s)):
        c = VD[c][VP[i % 8][int(ch)]]
    return c == 0


def luhn(s):
    t = 0
    for i, ch in enumerate(reversed(s)):
        d = int(ch) * (2 if i % 2 else 1)
        t += d - 9 if d > 9 else d
    return t % 10 == 0


def gstin_ok(s):
    al = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    t = 0
    for i, ch in enumerate(s[:14]):
        p = al.index(ch) * (2 if i % 2 else 1)
        t += p // 36 + p % 36
    return al[(36 - t % 36) % 36] == s[14] and 1 <= int(s[:2]) <= 38 or al[(36 - t % 36) % 36] == s[14] and s[:2] in ("97", "99")


def base58check(s):
    al, n = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz", 0
    for ch in s:
        if ch not in al:
            return False
        n = n * 58 + al.index(ch)
    try:
        b = n.to_bytes(25, "big")
    except OverflowError:
        return False
    return hashlib.sha256(hashlib.sha256(b[:21]).digest()).digest()[:4] == b[21:]


def bech32_ok(s):
    s = s.lower()
    cs, chk = "qpzry9x8gf2tvdw0s3jn54khce6mua7l", 1
    hrp, data = s[:2], s[3:]
    if any(c not in cs for c in data):
        return False
    for v in [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp] + [cs.index(c) for c in data]:
        top = chk >> 25
        chk = (chk & 0x1FFFFFF) << 5 ^ v
        for i, g in enumerate((0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)):
            chk ^= g if (top >> i) & 1 else 0
    return chk in (1, 0x2BC830A3)


def refang(t):
    t = re.sub(r"(?i)\bh(?:xx|\*\*|tt)p(s?)(?:\[:\]|:)//", r"http\1://", t)
    t = re.sub(r"(?i)\s?[\[({]\s?(?:\.|dot)\s?[\])}]\s?", ".", t)
    return re.sub(r"(?i)\s?[\[({]\s?(?:@|at)\s?[\])}]\s?", "@", t)


def spoken(t):
    """'lotus-trade dot com' -> 'lotus-trade.com'. Only before endings people really spell out."""
    return re.sub(r"(?i)\b([a-z0-9-]{3,63})\s+dot\s+(co\s+dot\s+in|bank\s+dot\s+in|gov\s+dot\s+in|com|in|org|net|co|site|shop|online|xyz|info|top|live|app|store|test)\b", lambda m: m[1] + "." + re.sub(r"(?i)\s+dot\s+", ".", m[2]), t)


WORDS = {}
for _set in ("zero one two three four five six seven eight nine", "shunya ek do teen char paanch chhah saat aath nau", "sunya ek do tin chaar panch chhe sat aat no", "poojyam onnu rendu moonu naalu anju aaru ezhu ettu ombathu",
             "शून्य एक दो तीन चार पांच छह सात आठ नौ", "पूज्य एक दो तीन चार पाँच छः सात आठ नौ", "பூஜ்யம் ஒன்று இரண்டு மூன்று நான்கு ஐந்து ஆறு ஏழு எட்டு ஒன்பது", "பூஜ்ஜியம் ஒண்ணு ரெண்டு மூணு நாலு அஞ்சு ஆறு ஏழு எட்டு ஒம்பது"):
    WORDS.update({w: str(i) for i, w in enumerate(_set.split())})
WORDS.update(oh="0", o="0")
INDIC = "\u0900-\u0dff"
MAILS = "gmail|yahoo|outlook|hotmail|rediffmail|protonmail|icloud"


def _digits(m):
    """'nine eight double seven' -> digits, only for a run that is long enough to be a number."""
    out, twice = "", 1
    for w in m[0].lower().replace(",", " ").replace("-", " ").split():
        if w in ("double", "triple"):
            twice = 2 if w == "double" else 3
        else:
            out, twice = out + WORDS[w] * twice, 1
    return out if len(out) >= 10 else m[0]


_W = "(?:double|triple|" + "|".join(sorted(map(re.escape, WORDS), key=len, reverse=True)) + ")"
SAID = re.compile(r"(?i)(?<!\w)%s(?:[ ,-]+%s){5,}(?!\w)" % (_W, _W))
SPACED_LINK = re.compile(r"(?i)\b(https?)(\s*[:;]\s*/\s*/?\s*|\s*//\s*)((?:[a-z0-9-]+\s?\.\s?){1,4}[a-z]{2,12})\b(\s*/\s*(?=[\w?]))?")


def tidy(t):
    """What Excel, chat apps and other scripts do to an address or a number is undone here, before the rules look at it."""
    t = "".join(str(unicodedata.digit(c)) if not c.isascii() and unicodedata.category(c) == "Nd" else unicodedata.normalize("NFKC", c) if "\uff01" <= c <= "\uff5e" else c
                for c in t if c not in "\u200b\u200c\u200d\u200e\u200f\u2060\ufeff\u00ad\u202a\u202b\u202c\u202d\u202e").replace("\u00a0", " ").replace("\u2011", "-").replace("\u2013", "-")
    t = re.sub("(?<=[A-Za-z0-9])(?=[%s])|(?<=[%s])(?=[A-Za-z0-9])" % (INDIC, INDIC), " ", t)  # "9876543210க்கு"
    t = re.sub(r"(?<![\d.])(\d{9,18})\.0+(?!\d)", r"\1", t)                                    # a number column read as decimals
    t = re.sub(r"(?i)(?<![\w.])(\d)\.(\d{7,17})E\+?(\d\d?)(?!\w)", lambda m: str(int(Decimal(m[0]))) if len(m[2]) >= int(m[3]) - 1 and int(m[3]) < 19 else m[0], t)
    t = re.sub(r"(?<![\d.])([6-9]\d{4})\.(\d{5})(?![\d.])", r"\1 \2", t)
    t = re.sub(r"(?i)\b(call(?:ed)?|ph|phone|mob|mobile|number|no|num|whatsapp|contact|tel|dial|cell)(?=(?:91|0)?[6-9]\d{9}(?!\d))", r"\1 ", t)
    t = re.sub(r"(?i)(?<![\w.@/-])((?:91|0)?[6-9]\d{9})(?=[a-z]{2,}\b)(?![\w.-]*@)", r"\1 ", t)
    t = SAID.sub(_digits, t)
    t = re.sub(r"(?i)(?<=[\w,;|)\]])(?=https?://)", " ", t)                                      # two links run together

    def link(m):
        loose = " " in m[2] or " " in m[3]
        return m[1] + "://" + (re.sub(r"\s", "", m[3]) + ("/" if m[4] else "") if loose else m[3] + (m[4] or ""))
    t = SPACED_LINK.sub(lambda m: m[0] if m[2] == "://" and " " not in m[3] else link(m), t)
    t = re.sub(r"(?i)\b([\w.+-]{2,64})\s+(?:at the rate(?: of)?|at|@)\s*(%s)\s*(?:\bdot\b|\.)\s*(com|in|co\.in)\b" % MAILS, r"\1@\2.\3", t)
    return re.sub(r"(?i)\b([\w.-]{2,64})(?:\s*(?:\bat the rate(?: of)?|\bat rate)\s*@?\s*|\s+@\s*|@\s+)([a-z]{2,16})\b", lambda m: m[1] + "@" + m[2] if m[2].lower() in UPI_HANDLES else m[0], t)


def puny(host):
    """The name as the browser asks for it. Letters of another alphabet that look like Latin ones become visible."""
    if host.isascii():
        return host
    try:
        return host.encode("idna").decode("ascii")
    except UnicodeError:
        return host


def role(text, e, header):
    """Whose identifier is it? Complainants often give their own number; that must not be treated as a suspect's."""
    if MINE_HEADER.search(header or ""):
        return "complainant"
    if SUSPECT_HEADER.search(header or ""):
        return "suspect"
    return "complainant" if MINE.search(text[max(0, e.get("start", 0) - 40):e.get("start", 0)]) else ""


def registrable(host):
    p = host.lower().strip(".").split(".")
    n = 3 if len(p) > 2 and len(p[-1]) == 2 and p[-2] in MULTI else 2
    return ".".join(p[-n:])


JOINED = set("paid sent called money amount account blocked fraud number time day call me him her them us it that this there then said told asked done lost gone back today yesterday morning evening bank police complaint help please loss reply message link otp pin".split())


def looks_like_domain(h):
    p = h.lower().split(".")
    return len(p) > 1 and p[-1] in ALL_TLDS and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", x) for x in p)


def phone_norm(d):
    d = re.sub(r"\D", "", d)
    if len(d) == 10:
        return "+91" + d
    if len(d) == 11 and d[0] == "0":
        return "+91" + d[1:]
    if len(d) == 12 and d[:2] == "91":
        return "+" + d
    if len(d) == 14 and d[:4] == "0091":
        return "+" + d[2:]
    return None


class Scan:
    def __init__(self, text, header):
        self.t, self.header, self.out, self.used = text, (header or "").replace("_", " "), [], []

    def free(self, a, b):
        return all(b <= x or a >= y for x, y in self.used)

    def add(self, typ, value, a, b, conf, note="", claim=True):
        self.out.append({"type": typ, "value": value, "raw": self.t[a:b], "start": a, "end": b, "confidence": conf, "note": note})
        if claim:
            self.used.append((a, b))

    def ctx(self, a):
        """Meaning given by the nearest keyword in the 40 characters before a number, else by the column name."""
        before, best = self.t[max(0, a - 40):a], (-1, None)
        for name, rx in CONTEXT:
            for m in rx.finditer(before):
                if m.end() > best[0]:
                    best = (m.end(), name)
        if best[1]:
            return best[1]
        if re.search(r"(?i)\bnumbers?\b", before):
            return next((name for name, rx in CONTEXT if rx.search(self.header)), "phone")
        return next((name for name, rx in CONTEXT if rx.search(self.header)), None)


def host_entity(s, host, a, b):
    host = host.lower().rstrip(".")
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
        s.add("ip", str(ip), a, b, .95, "from URL", False)
    except ValueError:
        if looks_like_domain(host):
            s.add("domain", host[4:] if host.startswith("www.") else host, a, b, .95, "from URL", False)


def extract(original, header=None):
    clean = tidy(original)
    text = spoken(refang(clean))
    s = Scan(text, header)
    fang = "defanged in source" if text != clean else ""

    for m in re.finditer(r"(?i)\bupi://pay\?[^\s\"'<>]+", text):
        pa = re.search(r"(?i)[?&]pa=([\w.+-]+(?:@|%40)[a-z0-9]+)", m[0])
        if pa:
            s.add("upi", pa[1].replace("%40", "@").lower(), m.start(), m.end(), .99, "from UPI payment link")
    def link(m, note=""):
        if not s.free(*m.span()):
            return
        u = m[0].rstrip(".,;:!?*")
        while u and u[-1] in ")]}" and u.count(u[-1]) > u.count({")": "(", "]": "[", "}": "{"}[u[-1]]):
            u = u[:-1].rstrip(".,;:!?")
        a, b = m.start(), m.start() + len(u)
        hm = re.match(r"(?i)(?:\w+://)?(?:[^/@\s]*@)?(\[[0-9a-f:.]+\]|[^/:?#]+)", u)
        if not hm or not ("." in hm[1] or ":" in hm[1]):
            return
        host = puny(hm[1].lower())
        if host != hm[1].lower():
            mixed = any("a" <= c <= "z" for c in hm[1].lower().rsplit(".", 1)[0]) and not re.search("[%s]" % INDIC, hm[1])
            u, note = u[:hm.start(1)] + host + u[hm.end(1):], "letters of another alphabet in the name, looks like %s" % hm[1] if mixed else "written as " + hm[1]
        s.add("url", ("https://" if note.startswith("written without") else "") + u, a, b, .99 if not note.startswith("written without") else .9, note or fang)
        host_entity(s, host, a, b)
        h, path = host[4:] if host.startswith("www.") else host, u.split("://", 1)[-1][len(host):] if u.lower().split("://", 1)[-1].startswith(host) else ""
        seg = re.match(r"(?::\d+)?/(?:@|joinchat/|channel/|in/)?([\w.+-]{3,})", path)
        if h in ("wa.me", "api.whatsapp.com"):
            d = re.search(r"\d{10,15}", path)
            if d:
                s.add("phone", phone_norm(d[0]) or "+" + d[0], a, b, .97, "from WhatsApp link", False)
        elif h in SOCIAL and seg:
            s.add("social", SOCIAL[h] + ":" + seg[1].lower(), a, b, .95, "", False)
    for m in re.finditer(r"(?i)\b(?:https?|ftp)://[^\s<>\"'|\\^`]+|\bwww\.[a-z0-9-]+\.[^\s<>\"'|\\^`]+", text):
        link(m)
    for m in re.finditer(r"(?i)(?<![\w.@/-])(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,18}(?::\d{2,5})?/[^\s<>\"'|\\^`,;]+", text):  # an address with a path but without https://
        host, rest = m[0].split("/", 1)
        if looks_like_domain(host.split(":")[0]) and host.split(".")[-1].lower() in TLDS and not looks_like_domain(rest.split("/")[0].rstrip(".,;:!?)")) and not re.fullmatch(r"\d+[.\d]*", host):
            link(m, "written without https")
    for m in re.finditer(r"(?<![\w.+-])([A-Za-z0-9][\w.+-]*)@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*)", text):
        if not s.free(*m.span()):
            continue
        local, dom = m[1], m[2].rstrip("-")
        first = dom.split(".")[0].lower()
        if looks_like_domain(dom):
            s.add("email", (local + "@" + dom).lower(), m.start(), m.end(), .98, fang)
        elif first in UPI_HANDLES:
            s.add("upi", (local + "@" + first).lower(), m.start(), m.start() + len(local) + 1 + len(first), .98, "known UPI handle")
        elif first in WEBMAIL:
            s.add("email", (local + "@" + first).lower(), m.start(), m.end(), .5, "incomplete address: ending missing")
        elif "." not in dom and re.fullmatch(r"[A-Za-z]{2,}[A-Za-z0-9]*", dom):
            s.add("upi", (local + "@" + dom).lower(), m.start(), m.end(), .6, "handle not in the known list")
    for m in re.finditer(r"(?<![\w@.])@([A-Za-z](?:[\w.]{1,30})\w)\b", text):
        if s.free(*m.span()):
            if m[1].lower() in UPI_HANDLES:
                s.add("upi_handle", "@" + m[1].lower(), *m.span(), .9, "handle without the account part")
            elif len(m[1]) >= 4:
                near = [(min(abs(p.start() - m.end()), abs(m.start() - p.end())), p[1].lower()) for p in PLATFORM.finditer(text) if m.start() - p.end() < 40 and p.start() - m.end() < 25] or \
                    [(0, p[1].lower()) for p in [PLATFORM.search(s.header)] if p]
                if near:
                    name = min(near)[1]
                    s.add("social", "%s:%s" % (PLATFORM_NAME.get(name, name), m[1].lower()), *m.span(), .8, "platform named nearby")
                else:
                    s.add("social", "@" + m[1].lower(), *m.span(), .7, "username, platform unknown")
    for m in HANDLE_AFTER.finditer(text):
        if s.free(*m.span(2)) and m[2].lower() not in NOT_HANDLE and not looks_like_domain(m[2]):
            s.add("social", "%s:%s" % (PLATFORM_NAME.get(m[1].lower(), m[1].lower()), m[2].lower().rstrip(".")), *m.span(2), .7, "named as an account on the platform")

    def each(rx, fn, flags=0):
        for m in re.finditer(rx, text, flags):
            if s.free(*m.span()):
                fn(m)

    each(r"\b(?:[0-9A-F]{2}([:-]))(?:[0-9A-F]{2}\1){4}[0-9A-F]{2}\b", lambda m: s.add("mac", m[0].upper().replace("-", ":"), *m.span(), .95), re.I)

    def ip(m):
        try:
            v = ipaddress.ip_address(m[0])
        except ValueError:
            return
        s.add("ip", str(v), *m.span(), .95, "" if v.is_global else "private or reserved address")
    each(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d]|\.\d)", ip)
    each(r"(?<![\w:])(?=[0-9a-f:]*[0-9a-f]{3})(?:[0-9a-f]{0,4}:){2,7}[0-9a-f]{0,4}(?![\w:])", ip, re.I)
    each(r"\b0x[a-f0-9]{40}\b", lambda m: s.add("crypto_wallet", m[0].lower(), *m.span(), .95, "Ethereum format"), re.I)
    each(r"\b[13][1-9A-HJ-NP-Za-km-z]{25,34}\b", lambda m: base58check(m[0]) and s.add("crypto_wallet", m[0], *m.span(), .99, "Bitcoin, checksum valid"))
    each(r"\bT[1-9A-HJ-NP-Za-km-z]{33}\b", lambda m: base58check(m[0]) and s.add("crypto_wallet", m[0], *m.span(), .99, "TRON, checksum valid"))
    each(r"\bbc1[a-z0-9]{11,71}\b", lambda m: bech32_ok(m[0]) and s.add("crypto_wallet", m[0].lower(), *m.span(), .99, "Bitcoin, checksum valid"), re.I)
    each(r"\b(?:[a-f0-9]{64}|[a-f0-9]{40}|[a-f0-9]{32})\b", lambda m: None if m[0].isdigit() else s.add(
        "file_hash", m[0].lower(), *m.span(), .9, {64: "SHA-256", 40: "SHA-1", 32: "MD5"}[len(m[0])] + " length"), re.I)
    each(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b", lambda m: gstin_ok(m[0].upper()) and s.add("gstin", m[0].upper(), *m.span(), .99, "checksum valid"), re.I)
    each(r"\b[LU]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6}\b", lambda m: s.add("cin", m[0], *m.span(), .95))
    each(r"\b[A-Z]{4}0[A-Z0-9]{6}\b", lambda m: s.add("ifsc", m[0].upper(), *m.span(), .9), re.I)
    each(r"\b[A-Z]{3}[ABCFGHLJPT][A-Z]\d{4}[A-Z]\b", lambda m: s.add("pan", m[0].upper(), *m.span(), .9), re.I)
    each(r"\b[A-Z]{3}\d{7}\b", lambda m: s.add("voter_id", m[0], *m.span(), .9 if re.search(r"(?i)voter|epic", text + s.header) else .55,
                                               "" if re.search(r"(?i)voter|epic", text + s.header) else "format only, no keyword nearby"))
    each(r"\b[A-PR-WY][1-9]\d{6}\b", lambda m: s.ctx(m.start()) == "passport" and s.add("passport", m[0], *m.span(), .9))
    each(r"\b([A-Z]{2})[ -]?(\d{1,2})[ -]?([A-Z]{1,3})[ -]?(\d{4})\b", lambda m: m[1] in STATES and s.add(
        "vehicle", "%s%02d%s%s" % (m[1], int(m[2]), m[3], m[4]), *m.span(), .85))
    each(r"(?i)\b[\w-]{2,60}\.apk\b", lambda m: s.add("apk", m[0].lower(), *m.span(), .9, "Android app file"))
    asked = bool(re.search(r"(?i)url|website|web ?site|domain|link", s.header))

    def bare(m):
        name, end = m[0].rsplit(".", 1)
        first = name.split(".")[-1]
        if not looks_like_domain(m[0]) or end.lower() in FILES and not asked or name.replace(".", "").isdigit() and not asked:
            return
        alone = asked or m[0].strip() == text.strip()
        if not alone and end.lower() not in TLDS and not re.search(r"[\d-]", name):
            return
        if not alone and end.lower() in SENTENCE and "." not in name and (end[0].isupper() and end[1:].islower() or first.lower() in JOINED):
            return  # "He called.In that call": a missing blank, not a website
        s.add("domain", re.sub(r"^www\.", "", m[0].lower()), *m.span(), .85, fang)
    each(r"(?i)\b(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,22}\b", bare)

    def other(m):
        host = puny(m[0].lower())
        if host.isascii() and looks_like_domain(host):
            s.add("domain", host, *m.span(), .85, "written as " + m[0])
    if not text.isascii():
        each(r"(?<![\w@.])(?=[\x00-\x7f]*[^\x00-\x7f])[\w\u0b80-\u0bff\u0900-\u097f-]{2,63}\.(?:com|in|net|org|xyz|shop|online|site|top|co|info|app|live)\b", other, re.I)

    # dates and amounts are recognised so they are not mistaken for identifiers or sent to the model; they are not indexed
    known = []
    for rx in (r"\b\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:[T ]\d{1,2}:\d\d(?::\d\d(?:\.\d+)?)?)?", r"\b\d{1,2}[-/.]\d{1,2}[-/.](?:\d{4}|\d{2})\b(?: \d{1,2}:\d\d(?::\d\d)?)?",
               r"(?i)\b\d{1,2}[- ](?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[- ,]+\d{2,4}\b", r"(?i)(?:₹|\brs\.?|\binr)\s*\d[\d,]*(?:\.\d+)?"):
        for m in re.finditer(rx, text):
            if s.free(*m.span()):
                s.used.append(m.span())
                known.append(m.span())

    def number(m):
        raw, d, a = m[0], re.sub(r"\D", "", m[0]), m.start()
        c, n = s.ctx(a), len(d)
        two = re.fullmatch(r"(\d{2,6}) ?- ?(\d{2,6})", raw)
        if two and c != "phone" and len(two[1]) == len(two[2]) and 0 < int(two[2]) - int(two[1]) < 200 or re.search(r"(?i)(?:\bpp\.?|\bpages?|\bissn|\bisbn(?:-1[03])?|\bdoi|\bvol\.?)[\s:.]*$", text[max(0, a - 14):a]):
            return  # pages 68814-68827 of a journal, a book number
        if c == "amount" and n >= 10 and not re.search(r"(?i)(?:rs|inr|₹|amount|amt|balance|price|fees?|rupees|रुपये|ரூபாய்|ரூ)\W{0,4}$", text[max(0, a - 16):a]) and not next((1 for k, rx in CONTEXT if k == "amount" and rx.search(s.header)), 0):
            c = None  # "paid the amount to 9876543210": the word belongs to something else
        sp = m.span()
        if n >= 20 and c in ("phone", None):  # several numbers in one cell
            many = list(re.finditer(r"(?<!\d)(?:0|91[ -]?)?[6-9]\d{4}[ -]?\d{5}(?!\d)", raw))
            if sum(len(re.sub(r"\D", "", q[0])) for q in many) == n:
                for q in many:
                    s.add("phone", phone_norm(q[0]), a + q.start(), a + q.end(), .9)
                return
        if raw.startswith("+"):
            if d.startswith("91") and n == 12 and d[2] in "6789" or not d.startswith("91") and 8 <= n <= 15:
                s.add("phone", "+" + d, *sp, .95)
            return
        if c in ("amount", "duration") and n < 10:
            return
        if c == "imei" and n in (15, 16):
            s.add("imei", d, *sp, .97 if luhn(d[:15]) and n == 15 else .6, "" if luhn(d[:15]) or n == 16 else "check digit does not match")
        elif c == "aadhaar" and n == 12:
            ok = d[0] in "23456789" and verhoeff(d)
            s.add("aadhaar", d, *sp, .98 if ok else .4, "checksum valid" if ok else "checksum does not match: likely a typing error")
        elif c == "account" and 9 <= n <= 18:
            s.add("bank_account", d, *sp, .85)
        elif c == "utr" and n in (12, 16, 22):
            s.add("utr", d, *sp, .85)
        elif c == "pincode" and n == 6 and d[0] != "0":
            s.add("pincode", d, *sp, .85)
        # an NCRP complaint number has 14 digits and begins with 2 or 3: one in ten passes the card check by chance
        elif 13 <= n <= 19 and d[0] in "3456" and luhn(d) and (c == "card" or n not in (14, 15) or n == 15 and d[:2] in ("34", "37")) and len(set(d)) > 1:
            s.add("card", d, *sp, .95 if c == "card" else .75, "checksum valid")
        elif n == 15 and luhn(d) and d[:2] in ("35", "86", "01", "99"):
            s.add("imei", d, *sp, .75, "checksum valid, no keyword nearby")
        elif n in (10, 11, 12, 14) and phone_norm(d) and phone_norm(d)[3] in "6789" and c != "amount":
            s.add("phone", phone_norm(d), *sp, .95 if c == "phone" else .85)
        elif n == 12 and d[0] in "23456789" and verhoeff(d) and re.fullmatch(r"\d{4}[ -]\d{4}[ -]\d{4}", raw):
            s.add("aadhaar", d, *sp, .85, "checksum valid")
        elif n == 12 and d[0] in "23456789" and verhoeff(d) and c is None:
            s.add("aadhaar", d, *sp, .5, "checksum fits, but about 1 in 10 random numbers do")
        elif c == "phone" and n in (10, 11) and re.match(r"0[1-8]\d", d):
            s.add("phone", "+91" + d[1:], *sp, .85, "landline")
        elif c == "phone" and 6 <= n <= 15 and d[0] != "0":
            s.add("phone", d, *sp, .6, "not an Indian mobile number")
        elif c == "phone" and re.fullmatch(r"1800\d{6,7}", d):
            s.add("phone", d, *sp, .9, "toll-free")
        elif " " in raw:  # several numbers written side by side
            for q in re.finditer(r"(?<!\d)(?:0|91[ -]?)?[6-9]\d{4}[ -]?\d{5}(?!\d)", raw):
                s.add("phone", phone_norm(q[0]), a + q.start(), a + q.end(), .8)

    each(r"(?<![\w.@-])(?<!\D/)\+?\d(?:[ -]?\d){5,59}(?![\w@]|\.\d)", number)
    for e in s.out:
        e["rule"] = "rule:" + e["type"]
    s.out.sort(key=lambda e: e["start"])
    return s.out, bool(s.out or known)


def recognised_without_entity(value, header):
    """True when a cell needs no further analysis: numbers, dates, short codes, or a column that is descriptive by design."""
    from .validate import is_number, parse_date
    h = (header or "").strip()
    return not value.strip() or bool(PLAIN_HEADER.match(h.replace(" ", "_"))) or is_number(value) or parse_date(value) is not None \
        or bool(re.fullmatch(r"(?i)yes|no|n/?a|null|none|true|false|nil|-+|in|out|incoming|outgoing|sms|voice|success|failed|pending", value.strip()))


def cell_entities(value, header=None):
    """Return (entities, recognised). Unrecognised cells go to the model."""
    if header and re.fullmatch(r"\s*0{2,}[6-9]\d{9}\s*", value) and re.search(r"(?i)mobile|phone|contact|whatsapp", header):
        value = value.strip().lstrip("0")  # Excel filled the number up with zeros
    ents, known = extract(value, header)
    if header and re.search(r"(?i)complaint|acknowledg|ticket|\bfir\b|case.?(?:no|id|num)", header) and re.fullmatch(r"[\d\s-]+", value):
        ents = [e for e in ents if e["type"] != "card"]  # the number of the complaint itself
    if not ents and header and NAME_HEADER.search(header.replace("_", " ")) and re.fullmatch(r"[^\W\d_][\w .'-]{1,60}", value.strip()):
        v = value.strip()
        ents = [{"type": "person_name", "value": " ".join(v.split()).title(), "raw": v, "start": 0, "end": len(v), "confidence": .7,
                 "note": "from column name", "rule": "rule:person_name"}]
    return ents, bool(ents) or known or recognised_without_entity(value, header)
