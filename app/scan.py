"""Host names, open ports and earlier pages of one website, in one list each.

Host names come from everything the reference websites answered. An officer starts the check of what is still online and which ports
are open; it is written to the log. The addresses of a delivery network are left out: their ports say nothing about the website.
"""
import json
import shutil
import threading

from . import config, pipeline, profile, refs, rules, store

SCHEMA = "CREATE TABLE IF NOT EXISTS site_scans(site_id INTEGER PRIMARY KEY, time TEXT, who TEXT, state TEXT, result TEXT);"
_busy = set()


def begin():
    with store.db() as c:
        c.executescript(SCHEMA)
        c.execute("UPDATE site_scans SET state='error', result='{\"error\":\"The app stopped during the check.\"}' WHERE state='running'")


def nmap():
    p = shutil.which("nmap")
    if not p and config.os.name == "nt":
        p = next((str(x) for x in (config.Path(r"C:\Program Files (x86)\Nmap\nmap.exe"), config.Path(r"C:\Program Files\Nmap\nmap.exe")) if x.exists()), None)
    return p or ""


def known(site):
    """What was collected without touching the website: host names with their sources, earlier pages, ports seen by others."""
    q = refs.asked_name(site["host"], True)
    hosts, urls, ports = {}, {}, {}
    if not q:
        return "", [], [], []
    for kind, value in refs.questions(site, True):
        for a in refs.answers(kind, value):
            for f in a["found"]:
                names = f.get("names", []) if f["k"] == "cert" else [f["d"]] if f["k"] in ("sub", "ip") and f.get("d") else []
                for n in names:
                    if n != q and n.endswith("." + q):
                        h = hosts.setdefault(n, {"name": n, "by": [], "last": ""})
                        h["last"] = max(h["last"], f.get("last") or "")
                        if a["name"] not in h["by"]:
                            h["by"].append(a["name"])
                if f["k"] == "url":
                    urls.setdefault(f["url"], {"url": f["url"], "last": f.get("last") or "", "by": a["name"]})
                if a["source"] == "internetdb" and f["k"] == "fact" and "Open ports" in f.get("text", ""):
                    ports[value] = f["text"].split("Open ports ")[1]
    return q, sorted(hosts.values(), key=lambda h: h["name"]), sorted(urls.values(), key=lambda u: u["url"]), [{"ip": k, "ports": v} for k, v in ports.items()]


def addresses(site):
    f = profile.facts(site["host"])
    info = f[0] if f else {}
    return [i["ip"] for i in info.get("ips", []) if ":" not in i["ip"] and refs.is_ip(i["ip"])][:3], profile.cdn_of(info, None)


def public(site):
    q, hosts, urls, seen = known(site)
    r = store.one("SELECT * FROM site_scans WHERE site_id=?", site["id"])
    res = json.loads(r["result"] or "{}") if r else {}
    now = {h["name"]: h for h in res.get("hosts", [])}
    return {"possible": bool(q), "domain": q, "hosts": [{**h, "ips": now.get(h["name"], {}).get("ips"), "any": now.get(h["name"], {}).get("any")} for h in hosts], "urls": urls[:300], "seen_ports": seen, "nmap": bool(nmap()),
            "scan": {"state": r["state"], "time": r["time"], "who": r["who"], **{k: res.get(k) for k in ("ports", "notes", "tool", "error", "cdn")}} if r else None}


def start(site, who):
    q, hosts, _, _ = known(site)
    if not q:
        raise ValueError("Practice and private addresses are not checked.")
    if site["id"] in _busy:
        raise ValueError("This website is being checked now.")
    ips, cdn = addresses(site)
    _busy.add(site["id"])
    store.run("INSERT OR REPLACE INTO site_scans(site_id,time,who,state,result) VALUES(?,?,?,'running','{}')", site["id"], store.now(), who)
    store.audit(site["case_id"], who, "hosts_and_ports_checked", {"website": site["host"], "hosts": len(hosts), "ip_addresses": [] if cdn else ips, "tool": "nmap" if nmap() else "own"})
    threading.Thread(target=_go, args=(site["id"], q, [h["name"] for h in hosts], [] if cdn else ips, cdn), daemon=True).start()


def _go(sid, q, hosts, ips, cdn):
    try:
        r = pipeline.worker_json("ports", [], json.dumps({"domain": q, "hosts": hosts, "ips": ips, "nmap": nmap()}), timeout=720)
        if cdn:
            r["notes"].append("The server stands behind %s. Its ports belong to that company and were not asked" % cdn)
        elif not ips:
            r["notes"].append("No public address is known for this website")
        store.run("UPDATE site_scans SET state='ok', result=?, time=? WHERE site_id=?", json.dumps({**r, "cdn": cdn}), store.now(), sid)
    except Exception as e:
        store.run("UPDATE site_scans SET state='error', result=? WHERE site_id=?", json.dumps({"error": str(e)[:300]}), sid)
    finally:
        _busy.discard(sid)
