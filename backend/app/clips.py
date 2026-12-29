"""Precise sentence clips cut on demand from the untouched originals and cached."""
import hashlib
import subprocess
import threading
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import config
from .pipeline.align import Edges
from .pipeline.asr import cache_paths

DIR = config.CACHE_DIR / "clips"
DIR.mkdir(parents=True, exist_ok=True)
_locks: dict[str, threading.Lock] = {}


def clip(segments: list[tuple[str, float, float]]) -> Path:
    """`segments`: (path, start, end). Several segments are joined without a gap."""
    key = hashlib.sha1(repr([(p, round(a, 2), round(b, 2)) for p, a, b in segments]).encode()).hexdigest()
    out = DIR / f"{key}.mp3"
    with _locks.setdefault(key, threading.Lock()):
        if not out.exists():
            cmd = ["ffmpeg", "-v", "error", "-y"]
            for p, a, b in segments:
                cmd += ["-ss", f"{max(0, a):.3f}", "-t", f"{max(0.1, b - a):.3f}", "-i", p]
            n = len(segments)
            cmd += ["-filter_complex", "".join(f"[{i}:a:0]" for i in range(n)) + f"concat=n={n}:v=0:a=1,afade=t=in:d=0.01[o]",
                    "-map", "[o]", "-ac", "1", "-c:a", "libmp3lame", "-b:a", "64k", "-f", "mp3", str(out) + ".tmp"]
            subprocess.run(cmd, check=True, capture_output=True)
            Path(str(out) + ".tmp").replace(out)
            _trim()
    return out


def _trim(limit=300_000_000):
    fs = sorted(DIR.glob("*.mp3"), key=lambda f: f.stat().st_mtime)
    if len(fs) % 50:
        return
    size = sum(f.stat().st_size for f in fs)
    while fs and size > limit:
        size -= fs[0].stat().st_size
        fs.pop(0).unlink(missing_ok=True)


@lru_cache(maxsize=24)
def edges(sha: str) -> Edges | None:
    p = cache_paths(sha)[1]
    return Edges([np.load(p)]) if p.exists() else None


def peaks(sha: str, a: float, b: float, n=400) -> list[float]:
    p = cache_paths(sha)[1]
    if not p.exists():
        return []
    e = np.load(p, mmap_mode="r")[max(0, int(a * 100)): int(b * 100)]
    if not len(e):
        return []
    v = np.clip((np.asarray(e) + 60) / 50, 0.02, 1)
    ix = np.linspace(0, len(v), min(n, len(v)) + 1).astype(int)
    return [round(float(v[i:max(i + 1, j)].max()), 3) for i, j in zip(ix, ix[1:])]
