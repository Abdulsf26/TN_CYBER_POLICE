"""Turn a recorded complaint into text on this computer. Nothing is sent anywhere.

stdin: {"audio": path, "language": "ta" or "en", "model": folder, "longest": seconds}    usage: python -m app.workers.speech <out.json>
Runs in its own process: a damaged file from a stranger cannot harm the app, and the memory of the model is given back.
"""
import json
import math
import os
import pathlib
import sys


def decode(path, longest):
    import av
    import numpy as np
    parts, n = [], 0
    with av.open(path, mode="r") as f:
        if not f.streams.audio:
            raise ValueError("The file has no sound.")
        rs = av.AudioResampler(format="s16", layout="mono", rate=16000)
        for frame in f.decode(f.streams.audio[0]):
            for r in rs.resample(frame):
                a = r.to_ndarray().reshape(-1)
                parts.append(a)
                n += len(a)
            if n > longest * 16000:
                raise ValueError("The recording is longer than %d minutes." % (longest // 60))
        for r in rs.resample(None):
            parts.append(r.to_ndarray().reshape(-1))
    a = np.concatenate(parts).astype(np.float32) / 32768 if parts else np.zeros(0, np.float32)
    if len(a) < 16000:
        raise ValueError("The recording is shorter than one second.")
    if float(np.sqrt(np.mean(a * a))) < .0008:
        raise ValueError("The recording is silent. Check the microphone.")
    peak = float(np.max(np.abs(a)))
    return a / peak * .9 if peak < .3 else a  # quiet telephones


def main(job):
    if not (pathlib.Path(job["model"]) / "model.bin").is_file():
        raise ValueError("Speech recognition is not installed. An administrator can run Setup.")
    a = decode(job["audio"], job["longest"])
    from faster_whisper import BatchedInferencePipeline, WhisperModel
    m = BatchedInferencePipeline(WhisperModel(job["model"], device="cpu", compute_type="int8", cpu_threads=min(4, os.cpu_count() or 2), local_files_only=True))
    segs, _ = m.transcribe(a, language=job["language"], beam_size=5, batch_size=2, chunk_length=15, without_timestamps=True)
    segs = [s for s in segs if s.text.strip()]
    text = " ".join(s.text.strip() for s in segs)
    if not text:
        raise ValueError("No speech was recognised. Speak closer to the microphone, or type the complaint.")
    size = sum(max(1, len(s.text)) for s in segs)
    return {"text": text, "seconds": round(len(a) / 16000, 1), "clear": round(100 * math.exp(sum(s.avg_logprob * max(1, len(s.text)) for s in segs) / size))}


if __name__ == "__main__":
    try:
        res = {"ok": True, **main(json.load(sys.stdin))}
    except ValueError as e:
        res = {"ok": False, "error": str(e)}
    except Exception as e:
        res = {"ok": False, "error": "This recording cannot be read (%s). Use WAV, MP3, M4A, OGG or WebM." % type(e).__name__}
    pathlib.Path(sys.argv[1]).write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
