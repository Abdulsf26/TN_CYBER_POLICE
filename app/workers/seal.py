"""Local evidence vault: AES-256-GCM copies of the originals plus an Ed25519-signed hash list.

stdin: {"op": "seal", "vault": dir, "keys": dir, "source": id, "files": [{"name","path","sha256"}]}
       {"op": "verify", "vault": dir, "keys": dir, "source": id, "files": [{"name","path"}], "quarantine": dir}
"""
import base64
import hashlib
import json
import os
import pathlib
import shutil
import sys
from datetime import datetime, timezone


def keys(d):
    from cryptography.hazmat.primitives import serialization as ser
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    d = pathlib.Path(d)

    def load(name, make):
        p = d / name
        if not p.exists():
            fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(make())
        return p.read_bytes()
    aes = load("vault.key", lambda: os.urandom(32))
    raw = load("signing.key", lambda: Ed25519PrivateKey.generate().private_bytes(ser.Encoding.Raw, ser.PrivateFormat.Raw, ser.NoEncryption()))
    sk = Ed25519PrivateKey.from_private_bytes(raw)
    pub = sk.public_key().public_bytes(ser.Encoding.Raw, ser.PublicFormat.Raw)
    (d / "signing.pub").write_text(base64.b64encode(pub).decode())
    return aes, sk


def seal(j):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    aes, sk = keys(j["keys"])
    out = pathlib.Path(j["vault"]) / str(j["source"])
    out.mkdir(parents=True)
    listed = []
    for i, f in enumerate(j["files"]):
        data = pathlib.Path(f["path"]).read_bytes()
        got = hashlib.sha256(data).hexdigest()
        if got != f["sha256"]:
            raise ValueError("%s changed before it was sealed" % f["name"])
        nonce = os.urandom(12)
        enc = out / ("%04d.enc" % i)
        enc.write_bytes(nonce + AESGCM(aes).encrypt(nonce, data, got.encode()))
        os.chmod(enc, 0o400)
        listed.append({"name": f["name"], "sha256": got, "size": len(data), "sealed_as": enc.name})
    man = json.dumps({"source": j["source"], "sealed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "files": listed},
                     ensure_ascii=False, indent=1).encode()
    (out / "hashes.json").write_bytes(man)
    (out / "hashes.sig").write_text(base64.b64encode(sk.sign(man)).decode())
    for n in ("hashes.json", "hashes.sig"):
        os.chmod(out / n, 0o400)
    return {"sealed": len(listed)}


def sign(j):
    """Sign one file (a list of hashes). The signature and the public key are stored next to it."""
    _, sk = keys(j["keys"])
    p = pathlib.Path(j["path"])
    p.with_name(p.name + ".sig").write_text(base64.b64encode(sk.sign(p.read_bytes())).decode())
    shutil.copyfile(pathlib.Path(j["keys"]) / "signing.pub", p.with_name("signing.pub"))
    return {"signed": p.name}


def check_signature(j):
    from cryptography.exceptions import InvalidSignature
    _, sk = keys(j["keys"])
    p = pathlib.Path(j["path"])
    try:
        sk.public_key().verify(base64.b64decode(p.with_name(p.name + ".sig").read_text()), p.read_bytes())
        return {"valid": True}
    except (InvalidSignature, ValueError, OSError):
        return {"valid": False}


def verify(j):
    from cryptography.exceptions import InvalidSignature, InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    aes, sk = keys(j["keys"])
    d = pathlib.Path(j["vault"]) / str(j["source"])
    try:
        man = (d / "hashes.json").read_bytes()
        sk.public_key().verify(base64.b64decode((d / "hashes.sig").read_text()), man)
    except (InvalidSignature, OSError, ValueError):
        return {"signature": False, "files": []}
    paths, out = {f["name"]: f["path"] for f in j["files"]}, []
    for f in json.loads(man)["files"]:
        r = {"name": f["name"], "sha256": f["sha256"], "vault": False, "working": "ok", "action": ""}
        try:
            raw = (d / f["sealed_as"]).read_bytes()
            data = AESGCM(aes).decrypt(raw[:12], raw[12:], f["sha256"].encode())
            r["vault"] = hashlib.sha256(data).hexdigest() == f["sha256"]
        except (OSError, InvalidTag, ValueError):
            data = None
        p = pathlib.Path(paths.get(f["name"], ""))
        if not paths.get(f["name"]) or not p.is_file():
            r["working"] = "missing"
        elif hashlib.sha256(p.read_bytes()).hexdigest() != f["sha256"]:
            r["working"] = "altered"
            q = pathlib.Path(j["quarantine"]) / ("%s_%s_%s" % (j["source"], datetime.now().strftime("%H%M%S%f"), p.name))
            os.chmod(p, 0o600)
            os.replace(p, q)
            r["action"] = "altered copy moved to quarantine"
        if r["working"] != "ok" and r["vault"] and paths.get(f["name"]):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
            os.chmod(p, 0o444)
            r["action"] = (r["action"] + "; " if r["action"] else "") + "restored from the vault"
        out.append(r)
    return {"signature": True, "files": out}


if __name__ == "__main__":
    job = json.load(sys.stdin)
    try:
        res = {"ok": True, **{"seal": seal, "verify": verify, "sign": sign, "check_signature": check_signature}[job["op"]](job)}
    except ImportError:
        res = {"ok": False, "error": "Encryption is not installed yet. Open Setup."}
    except Exception as e:
        res = {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}
    print(json.dumps(res))
