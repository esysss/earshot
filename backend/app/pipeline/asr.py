"""Offline speech recognition with word timestamps (NVIDIA Parakeet TDT via sherpa-onnx).

The transcript is used only to find WHERE each PDF sentence is spoken. It is never shown as, or
substituted for, the correct spelling. Results are cached by file hash, so retries are free.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

from .. import config
from .audio import HOP, SR, decode, envelope, sha256

_recognizer = None


def recognizer():
    global _recognizer
    if _recognizer is None:
        import sherpa_onnx

        d = config.MODEL_DIR / "parakeet"
        if not (d / "encoder.int8.onnx").exists():
            from huggingface_hub import snapshot_download

            snapshot_download(config.ASR_MODEL_REPO, local_dir=d)
        _recognizer = sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=str(d / "encoder.int8.onnx"), decoder=str(d / "decoder.int8.onnx"),
            joiner=str(d / "joiner.int8.onnx"), tokens=str(d / "tokens.txt"),
            num_threads=config.ASR_THREADS, model_type="nemo_transducer")
    return _recognizer


def chunk_bounds(env: np.ndarray, lo=16.0, hi=30.0) -> list[tuple[int, int]]:
    """Split at the quietest 200 ms between `lo` and `hi` seconds so that words are never cut."""
    smooth = np.convolve(env, np.ones(20) / 20, mode="same")
    out, a, n = [], 0, len(env)
    while n - a > hi * 100:
        w = smooth[a + int(lo * 100): a + int(hi * 100)]
        b = a + int(lo * 100) + int(np.argmin(w))
        out.append((a, b))
        a = b
    out.append((a, n))
    return out


def cache_paths(digest: str) -> tuple[Path, Path]:
    base = config.CACHE_DIR / "asr"
    base.mkdir(parents=True, exist_ok=True)
    return base / f"{digest}.{config.ASR_MODEL_NAME}.json", base / f"{digest}.env.npy"


def transcribe(path: Path, digest: str | None = None, progress=None) -> dict:
    digest = digest or sha256(path)
    jpath, epath = cache_paths(digest)
    if jpath.exists() and epath.exists():
        return json.loads(jpath.read_text(encoding="utf-8"))
    pcm = decode(path)
    env = envelope(pcm)
    rec = recognizer()
    words: list[list] = []  # [text, start, end]
    bounds = chunk_bounds(env)
    for i, (a, b) in enumerate(bounds):
        x = pcm[a * HOP: b * HOP].astype(np.float32) / 32768
        s = rec.create_stream()
        s.accept_waveform(SR, x)
        rec.decode_stream(s)
        off = a / 100
        for tok, ts in zip(s.result.tokens, s.result.timestamps):
            t = round(off + ts, 2)
            if tok.startswith((" ", "▁")) or not words:
                words.append([tok.strip(" ▁"), t, t + 0.08])
            else:
                words[-1][0] += tok
                if any(c.isalnum() for c in tok):
                    words[-1][2] = round(t + 0.08, 2)
        if progress:
            progress((i + 1) / len(bounds))
    words = [w for w in words if w[0]]
    np.save(epath, env)
    result = {"model": config.ASR_MODEL_NAME, "duration": len(pcm) / SR, "chunks": len(bounds), "words": words}
    tmp = jpath.with_suffix(".tmp")
    tmp.write_text(json.dumps(result), encoding="utf-8")
    tmp.replace(jpath)
    return result


if __name__ == "__main__":  # python -m app.pipeline.asr file1 file2 ...
    for p in sys.argv[1:]:
        t = time.time()
        r = transcribe(Path(p))
        print(Path(p).name[-8:], len(r["words"]), "words", round(r["duration"]), "s audio in", round(time.time() - t), "s", flush=True)
