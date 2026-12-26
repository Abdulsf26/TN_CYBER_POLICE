"""A saved website, opened as the whole screen in the browser of the officer and still cut off from everything.

Each opening gets a secret address of its own, because a sandboxed page cannot carry the sign-in. The pages come from app/clone.py:
no script of the website is left in them. Two more walls stand around them: the sandbox takes away their origin, so they cannot read
the app, open windows, send forms or start a download; the content rules let the browser load only files of this saved copy.
One small script of ours, known by a number that is new each time, closes pop-ups of the website and passes on the Esc key.
"""
import mimetypes
import secrets
import threading
import time
from urllib.parse import quote

from . import clone

LONGEST = 2 * 3600
OPEN, LOCK = {}, threading.Lock()
TYPES = {".css": "text/css; charset=utf-8", ".html": "text/html; charset=utf-8", ".svg": "image/svg+xml", ".webp": "image/webp", ".avif": "image/avif", ".woff": "font/woff", ".woff2": "font/woff2", ".ttf": "font/ttf", ".otf": "font/otf", ".ico": "image/x-icon", ".txt": "text/plain; charset=utf-8"}
HELP = r"""(()=>{const shut=/(^|[\s_-])(close|dismiss|btn-close|modal-close)([\s_-]|$)/i,free=()=>{for(const e of [document.documentElement,document.body])if(e)e.style.setProperty('overflow','auto','important')};
const layer=e=>{let r=null;for(;e&&e!==document.body&&e!==document.documentElement;e=e.parentElement){const s=getComputedStyle(e);if(s.position==='fixed'||s.position==='absolute'&&+s.zIndex>99)r=e}return r};
const backs=()=>document.querySelectorAll('.modal-backdrop,[class*="overlay" i],[class*="backdrop" i]').forEach(e=>{if(getComputedStyle(e).position==='fixed')e.style.setProperty('display','none','important')});
addEventListener('click',ev=>{const a=ev.target.closest('a');if(a&&a.getAttribute('href')==='#')ev.preventDefault();const b=ev.target.closest('button,a,[role=button],span,div,i,svg,img');
const said=e=>e&&(shut.test((e.getAttribute('class')||'')+' '+(e.id||''))||/^(close|dismiss|×|✕|✖|x)$/i.test((e.getAttribute('aria-label')||e.title||e.textContent||'').trim())||e.hasAttribute('data-dismiss')||e.hasAttribute('data-bs-dismiss'));
let l=null;if(said(b)||said(b&&b.parentElement))l=layer(b);else if(getComputedStyle(ev.target).position==='fixed'){const r=ev.target.getBoundingClientRect();if(r.width>innerWidth*.95&&r.height>innerHeight*.95)l=ev.target}
if(l){ev.preventDefault();l.style.setProperty('display','none','important');backs();free()}},true);
addEventListener('keydown',e=>{if(e.key==='Escape')parent.postMessage('close-site','*')},true)})()"""


def start(jid, c, who):
    if not c.pages:
        raise ValueError("No page of this website was saved.")
    first = next((p for p in c.pages if p["label"] == "Main page"), c.pages[0])
    token, now = secrets.token_urlsafe(24), time.monotonic()
    with LOCK:
        for k in [k for k, v in OPEN.items() if now - v["born"] > LONGEST]:
            del OPEN[k]
        for k in [k for k, v in OPEN.items() if v["who"] == who][:-3]:
            del OPEN[k]
        OPEN[token] = {"copy": c, "who": who, "born": now, "job": jid}
    return {"token": token, "address": "site/%s/%s" % (token, quote(first["path"]))}


def close(token, who):
    with LOCK:
        if token in OPEN and OPEN[token]["who"] == who:
            del OPEN[token]
            return True
    return False


def drop(who):
    """The person has signed out."""
    with LOCK:
        for k in [k for k, v in OPEN.items() if v["who"] == who]:
            del OPEN[k]


def read(token, path):
    """(bytes, type, rules) of one file."""
    v = OPEN.get(token)
    if not v or time.monotonic() - v["born"] > LONGEST or path not in v["copy"].files:
        raise KeyError("Not found")
    data, ext, nonce = v["copy"].read(path), "." + path.rsplit(".", 1)[-1].lower(), ""
    if ext == ".html":
        nonce = secrets.token_urlsafe(16)
        data = data.replace(clone.GUARD.encode(), b"") + ("<script nonce=\"%s\">%s</script>" % (nonce, HELP)).encode()
    rules = "sandbox%s; default-src 'none'; img-src 'self' data:; style-src 'self' 'unsafe-inline' data:; font-src 'self' data:; media-src 'self' data:; frame-src 'self'; %sform-action 'none'; base-uri 'none'" % (" allow-scripts" if nonce else "", "script-src 'nonce-%s'; " % nonce if nonce else "")
    return data, TYPES.get(ext) or mimetypes.guess_type(path)[0] or "application/octet-stream", rules
