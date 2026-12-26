"""Tamil complaints: what the English word lists need to know. A small glossary, not a translation.

The key words found are added in English beside the original when a website is assessed. The original text is never changed.
"""
import re

WORDS = [("கடன்|லோன்", "loan"), ("முதலீ|இன்வெஸ்ட்", "investment"), ("வேலை|ஜாப்", "job"), ("பகுதி ?நேர", "part time work from home"), ("வங்கி|பேங்க்|பாங்க்", "bank"), ("கேஒய்சி|கே ?ஒய் ?சி", "KYC update"),
         ("ஓடிபி|ஒடிபி|ஓ ?டி ?பி", "OTP"), ("கடவுச் ?சொல்|பாஸ்வேர்ட்", "password"), ("ஆதார்", "Aadhaar"), ("பான் (?:கார்டு|எண்)", "PAN"), ("பங்கு ?ச்? ?சந்தை|ஷேர் மார்க்கெட்|டிரேடிங்", "share market trading"), ("கிரிப்டோ|பிட்காயின்", "cryptocurrency bitcoin"),
         ("சூதாட்ட|பந்தய|பெட்டிங்", "betting gambling"), ("லாட்டரி|பரிசு", "lottery prize"), ("பொருள்|ஆர்டர்|ஷாப்பிங்", "ordered product online shopping"), ("டெலிவரி", "delivery"), ("தள்ளுபடி|ஆஃபர்", "discount offer"), ("வருமான ?வரி|இன்கம் ?டாக்ஸ்", "income tax refund"),
         ("அரசு|அரசாங்க", "government"), ("காவல்|போலீஸ்|சிபிஐ", "police"), ("டிக்கெட்", "ticket booking"), ("வாடிக்கையாளர் ?சேவை|கஸ்டமர் ?கேர்", "customer care support"), ("முன் ?பணம்|கட்டணம்", "advance fee payment"), ("லாபம்|இரட்டிப்பு", "profit double returns"),
         ("ஏமாற்ற|மோசடி|ஏமாந்", "cheated fraud"), ("திரும்ப(?:ப்|க்)? ?(?:தரவில்லை|கிடைக்கவில்லை|வரவில்லை)|பணம் எடுக்க முடியவில்லை", "unable to withdraw money refund"), ("டெபாசிட்", "deposit"), ("டெலிகிராம்", "Telegram"), ("வாட்ஸ் ?அ?ஆ?ப்", "WhatsApp"),
         ("யுபிஐ|யூபிஐ", "UPI"), ("கூகுள் ?பே|ஜி ?பே", "Google Pay"), ("க்யூஆர்|கியூஆர்", "QR code"), ("செயலி|ஆப்", "app"), ("பணம் அனுப்பி|பணம் செலுத்தி", "paid money transferred")]
RX = [(re.compile(r"(?:%s)" % a), b) for a, b in WORDS]
ENDS = {"காம்": "com", "இன்": "in", "ஆர்க்": "org", "நெட்": "net", "ஷாப்": "shop", "ஆன்லைன்": "online", "ஆப்": "app", "லைவ்": "live"}


def hints(t):
    if not re.search(r"[\u0b80-\u0bff]", t or ""):
        return ""
    return " ".join(dict.fromkeys(b for rx, b in RX if rx.search(t)))


def spoken_address(t):
    """"lotus-trade டாட் காம்" -> "lotus-trade dot com", which the rules can read."""
    return re.sub(r"\s*(?:டாட்|டொட்|புள்ளி)\s*(%s|[a-z]{2,8})" % "|".join(ENDS), lambda m: " dot " + ENDS.get(m[1], m[1]), t, flags=re.I)
