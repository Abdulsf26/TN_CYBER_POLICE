"""Read QR codes in saved images and cut each one out as evidence. Nothing is opened or paid.

stdin: {"images": [paths], "out": dir}    usage: python -m app.workers.qr <out.json>
"""
import hashlib
import json
import pathlib
import sys


def main(job):
    import cv2
    import numpy as np
    dets, found, seen = (cv2.QRCodeDetectorAruco(), cv2.QRCodeDetector()), [], set()
    out = pathlib.Path(job["out"])
    for path in job["images"][:60]:
        data = pathlib.Path(path).read_bytes()
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if img is None or img.shape[0] * img.shape[1] > 60_000_000 or min(img.shape[:2]) < 40:
            continue
        for scale in (1, 2):
            im = img if scale == 1 else cv2.resize(img, None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST) if max(img.shape[:2]) < 2500 else None
            if im is None:
                continue
            hits = []
            for det in dets:  # the marker-based detector reads far more reliably; the older one is the second chance
                ok, texts, pts, _ = det.detectAndDecodeMulti(im)
                hits = [(t, p) for t, p in zip(texts, pts) if t] if ok else []
                if hits:
                    break
            for text, p in hits:
                if text in seen:
                    continue
                seen.add(text)
                (x0, y0), (x1, y1) = np.maximum(p.min(0) - 16, 0).astype(int), (p.max(0) + 16).astype(int)
                ok2, png = cv2.imencode(".png", im[y0:y1, x0:x1])
                name = "qr_%s.png" % hashlib.sha256(text.encode()).hexdigest()[:12]
                out.mkdir(parents=True, exist_ok=True)
                (out / name).write_bytes(png.tobytes())
                found.append({"payload": text[:2000], "image": name, "sha256": hashlib.sha256(png.tobytes()).hexdigest(), "from": pathlib.Path(path).name})
            if hits:
                break
    return found


if __name__ == "__main__":
    try:
        res = {"ok": True, "codes": main(json.load(sys.stdin))}
    except ImportError as e:
        res = {"ok": False, "error": "%s is not installed yet. Open Setup." % e.name}
    except Exception as e:
        res = {"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:300])}
    pathlib.Path(sys.argv[1]).write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
