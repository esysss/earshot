"""FFmpeg / FFprobe helpers: probing, integrity checks, decoding and loudness envelopes."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path

import numpy as np

SR = 16000
HOP = 160  # 10 ms


class AudioError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def sequence_from_name(name: str) -> int | None:
    """Trailing number of the file name: '... (Unabridged) - 07.m4b' -> 7."""
    m = re.search(r"(\d+)\D*$", Path(name).stem)
    return int(m.group(1)) if m else None


def probe(path: Path) -> dict:
    cmd = ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-show_chapters", "-of", "json", str(path)]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise AudioError(f"FFprobe could not read {path.name}: {r.stderr.strip()[:300]}")
    j = json.loads(r.stdout)
    audio = next((s for s in j["streams"] if s["codec_type"] == "audio"), None)
    if not audio:
        raise AudioError(f"{path.name} has no audio stream")
    fmt = j["format"]
    tags = {k.lower(): v for k, v in fmt.get("tags", {}).items()}
    track = re.match(r"(\d+)(?:/(\d+))?", tags.get("track", ""))
    return {
        "codec": audio["codec_name"],
        "sample_rate": int(audio.get("sample_rate", 0)),
        "channels": audio.get("channels"),
        "bitrate": int(fmt.get("bit_rate", 0)),
        "duration": float(fmt["duration"]),
        "size": int(fmt["size"]),
        "track": int(track.group(1)) if track else None,
        "track_total": int(track.group(2)) if track and track.group(2) else None,
        "tags": tags,
        "markers": [
            {"title": c.get("tags", {}).get("title", ""), "start": float(c["start_time"]), "end": float(c["end_time"])}
            for c in j.get("chapters", [])
        ],
    }


def decode(path: Path) -> np.ndarray:
    """Decode a whole file to 16 kHz mono int16. Raises if the decoder reports errors or audio is truncated."""
    cmd = ["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0 or not r.stdout:
        raise AudioError(f"Could not decode {path.name}: {r.stderr.decode(errors='replace')[:300]}")
    return np.frombuffer(r.stdout, dtype=np.int16)


def envelope(pcm: np.ndarray) -> np.ndarray:
    """RMS level in dBFS every 10 ms."""
    n = len(pcm) // HOP
    x = pcm[: n * HOP].reshape(n, HOP).astype(np.float32) / 32768
    return (20 * np.log10(np.sqrt((x**2).mean(axis=1)) + 1e-6)).astype(np.float32)
