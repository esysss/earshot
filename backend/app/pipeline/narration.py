"""Compare what the book prints with what the narrator says.

The speech transcript is evidence, never the spelling authority. Differences that are only spelling
(sound-alikes, compounds, numbers, British and American forms) are removed first. What is left may be a
real change by the narrator or a recognition mistake, so a second, unrelated recogniser listens to
those clips. See `verdict` for how the two are combined.
"""
from __future__ import annotations

import difflib
import json
import re
import subprocess
import unicodedata
from functools import lru_cache

import numpy as np

from .. import config
from ..textnorm import SMALL, norm_words
from . import asr
from .audio import SR

UK_US = [(r"our(?=s|ed|ing|al|ably|able|ite|less|ful|hood|$)", "or"), (r"is(?=e|es|ed|ing|ation|ations|er|ers)", "iz"),
         (r"yse", "yze"), (r"ll(?=ed|ing|er|ers)", "l"), (r"tre(?=s|$)", "ter"), (r"ae|oe", "e"), (r"ence$", "ense"),
         (r"ogue", "og"), (r"mme$", "m"), (r"grey", "gray"), (r"ph", "f"), (r"ey$", "y"), (r"que$", "ck")]
SAY = {"mr": "mister", "mrs": "missus", "dr": "doctor", "vs": "versus", "st": "saint", "etc": "etcetera", "&": "and",
       "percent": "per cent", "alright": "all right", "til": "till", "yknow": "you know",
       "foregone": "forgone", "aleksandr": "alexander", "shuster": "schuster", "ii": "two", "iii": "three", "ah": "a"}
FILLER = {"uh", "um", "mm", "hmm", "mhm", "eh"}


@lru_cache(maxsize=1)
def _cmu():
    import cmudict

    return cmudict.dict()


@lru_cache(maxsize=100000)
def sounds(w: str) -> frozenset:
    return frozenset(" ".join(re.sub(r"\d", "", p) for p in ph) for ph in _cmu().get(w, []))


@lru_cache(maxsize=100000)
def plain(w: str) -> str:
    w = "".join(ch for ch in unicodedata.normalize("NFD", w) if not unicodedata.combining(ch))
    for a, b in UK_US:
        w = re.sub(a, b, w)
    return w


def _phones(ws) -> set[str]:
    out = {""}
    for w in ws:
        s = sounds(w)
        if not s:
            return set()
        out = {f"{o} {x}".strip() for o in out for x in s}
        if len(out) > 64:
            return set()
    return out


def same(a: list[str], b: list[str]) -> bool:
    """True when two word groups are the same words written differently."""
    a = " ".join(SAY.get(w, w) for w in a).split()
    b = " ".join(SAY.get(w, w) for w in b).split()
    if "".join(a) == "".join(b) or plain("".join(a)) == plain("".join(b)):
        return True
    return bool(a and b and _phones(tuple(a)) & _phones(tuple(b)))


def compare(printed: list[str], heard: list[str]) -> list[dict]:
    """Differences that remain after spelling variants are ignored; indices refer to `printed`."""
    heard = [w for w in heard if w not in FILLER]
    out = []
    for op, i0, i1, j0, j1 in difflib.SequenceMatcher(None, printed, heard, autojunk=False).get_opcodes():
        if op == "equal" or same(printed[i0:i1], heard[j0:j1]):
            continue
        # "a big cat" / "the big cat" may arrive as one block: peel off equivalent edges.
        moved = True
        while moved and i0 < i1 and j0 < j1:
            moved = False
            for n, m in ((1, 1), (1, 2), (2, 1), (1, 3), (3, 1)):
                if i0 + n <= i1 and j0 + m <= j1 and same(printed[i0:i0 + n], heard[j0:j0 + m]):
                    i0, j0, moved = i0 + n, j0 + m, True
                    break
                if i0 + n <= i1 and j0 + m <= j1 and same(printed[i1 - n:i1], heard[j1 - m:j1]):
                    i1, j1, moved = i1 - n, j1 - m, True
                    break
        if i0 == i1 and j0 == j1:
            continue
        # a compound may have one half outside the block: "none | the less"
        done = False
        for l in (0, 1):
            for r in (0, 1):
                if (l or r) and i0 - l >= 0 and j0 - l >= 0 and i1 + r <= len(printed) and j1 + r <= len(heard) \
                        and same(printed[i0 - l:i1 + r], heard[j0 - l:j1 + r]):
                    done = True
        if done:
            continue
        out.append({"kind": "omitted" if j0 == j1 else "added" if i0 == i1 else "changed",
                    "at": i0, "to": i1, "printed": " ".join(printed[i0:i1]), "heard": " ".join(heard[j0:j1]), "span": [j0, j1]})
    return out


def as_written(text: str, a: int, b: int) -> str:
    """The original spelling (capitals, apostrophes) behind normalised words a to b."""
    if a == b:
        return ""
    k, out = 0, []
    for raw in text.split():
        n = len([w for w in norm_words(raw) if w not in FILLER])
        if n and k < b and k + n > a:
            out.append(raw)
        k += n
    if k != len([w for w in norm_words(text) if w not in FILLER]):
        return ""
    return " ".join(out).strip(" .,;:!?()[]“”\"‘…—–-*")


def spelled(diffs: list[dict], text: str, heard: str) -> list[dict]:
    """Add the written forms for display; comparison itself uses normalised words."""
    for d in diffs:
        d["show_printed"] = as_written(text, d["at"], d["to"]) or d["printed"]
        d["show_heard"] = as_written(heard, *d.pop("span")) or d["heard"]
    return diffs


# ---------------------------------------------------------------- what was heard

SECOND = "small.en"        # OpenAI Whisper, run offline by faster-whisper
_second = None


def heard_words(words: dict[int, list], order: list[int], f0: int, t0: float, f1: int, t1: float) -> str:
    """The first recogniser's own words inside a span, taken from the cached transcript."""
    a, b = order.index(f0), order.index(f1)
    return " ".join(w[0] for i in range(a, b + 1) for w in words[order[i]]
                    if (i > a or w[1] >= t0 - 0.05) and (i < b or w[1] < t1 - 0.02))


def second_cache() -> dict:
    p = config.CACHE_DIR / "asr" / f"second.{SECOND}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def save_second(d: dict) -> None:
    p = config.CACHE_DIR / "asr" / f"second.{SECOND}.json"
    t = p.with_suffix(".tmp")
    t.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    t.replace(p)


def clip_key(segs) -> str:
    return "|".join(f"{sha[:16]}:{a:.2f}-{b:.2f}" for sha, _, a, b in segs)


def second_opinion(segs) -> str:
    """Transcribe one clip with the second recogniser. It is never told what the book prints."""
    global _second
    if _second is None:
        from faster_whisper import WhisperModel

        _second = WhisperModel(SECOND, device="cpu", compute_type="int8", cpu_threads=config.ASR_THREADS,
                               download_root=str(config.MODEL_DIR))
    pcm = []
    for _, path, a, b in segs:
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0, a - 0.1):.3f}", "-t", f"{b - a + 0.2:.3f}", "-i", str(path),
                            "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"], capture_output=True, check=True)
        pcm.append(np.frombuffer(r.stdout, np.int16))
    x = np.concatenate(pcm).astype(np.float32) / 32768
    out, _ = _second.transcribe(x, language="en", beam_size=5, condition_on_previous_text=False, without_timestamps=True)
    return " ".join(s.text.strip() for s in out)


# ---------------------------------------------------------------- verdict

MATCH, DIFFERS, REVIEW = "match", "differs", "review"


def _known(words: str) -> bool:
    return all(w in _cmu() for w in words.split())


def _misheard_name(d: dict) -> bool:
    """'bachofens' heard as 'bachoffens': a non-word that resembles the print is a recogniser spelling."""
    if d["kind"] != "changed" or (_known(d["heard"]) and _known(d["printed"])):
        return False
    a, b = plain(d["printed"].replace(" ", "")), plain(d["heard"].replace(" ", ""))
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.6


FORMAT = {"hundred", "thousand", "point", "zero", "percent", "per", "cent"}


def _number_format(d: dict, printed: list[str]) -> bool:
    """'4:5' heard as '4.5', '50 percent' written as '50%', 'one hundred' as 'a hundred': the writing of numbers only."""
    p, h = d["printed"].split(), d["heard"].split()
    w = set(p + h)
    if w <= FORMAT | {"and", "one", "a"} and w & FORMAT:
        return True
    after = printed[d["to"]] if d["to"] < len(printed) else ""
    return after in ("hundred", "thousand", "million") and w <= {"one", "a"}


def _doubtful(d: dict) -> bool:
    """Two recognisers can share a mistake: 'oedipal' as 'eatable'. An unrelated content word needs a person."""
    p, h = d["printed"].split(), d["heard"].split()
    if d["kind"] != "changed" or (set(p) <= SMALL and set(h) <= SMALL):
        return False
    if len(p) == len(h) > 1:
        return any(_doubtful({"kind": "changed", "printed": x, "heard": y}) for x, y in zip(p, h) if x != y)
    a, b = plain("".join(p)), plain("".join(h))
    if min(len(a), len(b)) > 1 and (a.startswith(b) or b.startswith(a)):
        return False
    # Quite different words heard alike by both are a real change; near-alike ones may be a shared mishearing.
    return 0.33 < difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() < 0.8


def _overlap(a: dict, b: dict) -> bool:
    if a["at"] == a["to"] or b["at"] == b["to"]:
        return a["at"] <= b["to"] and b["at"] <= a["to"]
    return a["at"] < b["to"] and b["at"] < a["to"]


def verdict(printed: list[str], first: str, second: str | None, next_word: str = "", prev_word: str = "") -> dict:
    """Combine both recognisers.

    A difference counts as real only when both hear the same thing at the same place. If one of them hears the
    printed words there, the difference is dismissed. If both disagree with the page but not in the same way,
    or there is no second transcript, a person has to listen.
    """
    d1 = [d for d in compare(printed, norm_words(first)) if not _misheard_name(d) and not _number_format(d, printed)]
    if not d1:
        return {"status": MATCH, "diffs": [], "reasons": []}
    if second is None:
        return {"status": REVIEW, "diffs": [{**d, "sure": False} for d in d1],
                "reasons": ["One recogniser heard different words, and there is no second opinion yet."]}
    d2 = [d for d in compare(printed, norm_words(second)) if not _misheard_name(d) and not _number_format(d, printed)]
    out, reasons = [], []
    for d in d1:
        near = [e for e in d2 if _overlap(d, e)]
        if not near:
            continue
        sure = any((d["at"], d["to"]) == (e["at"], e["to"]) and (d["heard"] == e["heard"] or (d["heard"] and e["heard"] and same(d["heard"].split(), e["heard"].split())))
                   for e in near)
        if sure and d["kind"] == "added" and d["at"] in (0, len(printed)):
            w = d["heard"].split()
            if (d["at"] and next_word and w[-1] == next_word) or (not d["at"] and prev_word and w[0] == prev_word):
                sure = False
                reasons.append("The clip may contain a word of the neighbouring sentence.")
        if sure and d["kind"] == "changed" and (d["at"] == 0 or d["to"] == len(printed)) and len(d["heard"].split()) > len(d["printed"].split()):
            sure = False
            reasons.append("The clip may contain words of the neighbouring sentence.")
        if sure and _doubtful(d):
            sure = False
            reasons.append(f"Both recognisers heard something else for “{d['printed']}”, but the words sound alike, so this may be a shared mistake.")
        out.append({**d, "sure": sure, **({} if sure else {"second": near[0]["heard"]})})
    if any(not d["sure"] for d in out) and not reasons:
        reasons.append("Both recognisers disagree with the page here, but not in the same way.")
    return {"status": REVIEW if reasons else DIFFERS if out else MATCH, "diffs": out, "reasons": reasons}


def timing_reasons(n: int, found: list[int], confidence: float, seconds: float, extra: int) -> list[str]:
    """Plain-language causes for an uncertain position."""
    out = []
    if len(found) < n:
        out.append(f"Only {len(found)} of {n} printed words were recognised at this place." if found else "None of the printed words were recognised here.")
    if found and found[0] > 0:
        out.append("The first word was not recognised, so the start may be off.")
    if found and found[-1] < n - 1:
        out.append("The last word was not recognised, so the end may be off.")
    if extra > max(1, n * 0.15):
        out.append(f"The narration contains {extra} more words than the page.")
    rate = n / max(seconds, 0.1)
    if rate > 7 or (rate < 0.7 and seconds > 4):
        out.append(f"{n} words in {seconds:.1f} seconds is not a plausible speaking speed.")
    if n <= 2 and len(found) < n:
        out.append("The sentence is very short, so there is little to compare.")
    return out or [f"The match scored {confidence:.0%}, below the 80% needed."]


# ---------------------------------------------------------------- database

class Transcripts(dict):
    """Cached word lists, read when first needed. A missing cache gives None."""

    def __init__(self, fs):
        super().__init__()
        self.fs = fs

    def __missing__(self, i):
        p = asr.cache_paths(self.fs[i]["sha256"])[0]
        self[i] = json.loads(p.read_text(encoding="utf-8"))["words"] if p.exists() else None
        return self[i]


def book_audio(c, book: int) -> tuple[dict, list[int], dict]:
    fs = {f["id"]: f for f in c.execute("SELECT * FROM audio_files WHERE book_id=? AND status='transcribed' ORDER BY seq,id", [book])}
    return fs, list(fs), Transcripts(fs)


def clip_segments(fs, order, a) -> list[tuple]:
    i, j = order.index(a["audio_file_id"]), order.index(a["end_file_id"])
    return [(fs[k]["sha256"], fs[k]["path"], a["start"] if n == 0 else 0.0, a["end"] if i + n == j else fs[k]["duration"])
            for n, k in enumerate(order[i:j + 1])]


def check_edges(v: dict, printed: list[str], fs, a, cache: dict, listen: bool) -> int:
    """A word missing at the very start or end of a clip may be cut off rather than unspoken: listen to a wider clip."""
    new, n = 0, len(printed)
    for d in v["diffs"]:
        head, tail = d["at"] == 0, d["to"] == n
        if d["kind"] == "added" or not (head or tail) or not d["sure"]:
            continue
        f, t = (a["audio_file_id"], a["start"]) if head else (a["end_file_id"], a["end"])
        seg = [(fs[f]["sha256"], fs[f]["path"], max(0.0, t - 3), min(fs[f]["duration"], t + 3))]
        key = "edge:" + clip_key(seg)
        if key not in cache:
            if not listen:
                continue
            try:
                cache[key] = second_opinion(seg)
                new += 1
            except Exception:
                continue
        want = "".join(printed[0:d["to"] + 1] if head else printed[max(0, d["at"] - 1):])
        if want in "".join(norm_words(cache[key])):
            d["sure"] = False
            v["status"] = REVIEW
            v["reasons"].append(f"With more audio around it, the printed words are heard. The {'start' if head else 'end'} of the clip may be cut.")
    return new


def analyse(c, book: int, sentence: int | None = None, listen: bool = False, progress=None) -> dict:
    """Classify every practised sentence. Decisions made by the user are never overwritten.

    listen=True runs the second recogniser where the first found a difference (used during import).
    """
    fs, order, words = book_audio(c, book)
    q = c.execute("""SELECT s.id,s.text,a.*,n.decided_by,n.queue FROM sentences s JOIN chapters ch ON ch.id=s.chapter_id
        LEFT JOIN sentence_audio a ON a.sentence_id=s.id LEFT JOIN narration n ON n.sentence_id=s.id
        WHERE s.book_id=? AND s.kind='body' AND ch.included=1 ORDER BY s.position""", [book]).fetchall()
    cache, new, failed = second_cache(), 0, None
    texts = [norm_words(r["text"]) for r in q]
    todo = []
    for k, r in enumerate(q):
        if r["decided_by"] == "user" or (sentence and r["id"] != sentence):
            continue
        usable = r["status"] and r["audio_file_id"] in fs and r["end_file_id"] in fs
        if usable and (words[r["audio_file_id"]] is None or words[r["end_file_id"]] is None):
            continue        # the transcript cache was deleted: keep the stored result
        first = heard_words(words, order, r["audio_file_id"], r["start"], r["end_file_id"], r["end"]) if usable else ""
        key = clip_key(clip_segments(fs, order, r)) if usable else None
        needs = usable and (r["status"] == "review" or bool(compare(texts[k], norm_words(first))))
        todo.append((k, r, usable, first, key, needs))
    jobs = [t for t in todo if t[5] and t[4] not in cache] if listen else []
    for i, t in enumerate(jobs):
        try:
            cache[t[4]] = second_opinion(clip_segments(fs, order, t[1]))
            new += 1
        except Exception as e:   # the model is unavailable: everything unclear goes to the review queue instead
            failed = f"{type(e).__name__}: {e}"
            break
        if i % 20 == 19:
            save_second(cache)
        if progress:
            progress((i + 1) / len(jobs))
    if new:
        save_second(cache)
    rows, count = [], {MATCH: 0, DIFFERS: 0, REVIEW: 0}
    for k, r, usable, first, key, _ in todo:
        second = cache.get(key) if key else None
        if not usable or r["status"] == "unmatched":
            v = {"status": REVIEW, "diffs": [], "reasons": ["No matching narration was found for this sentence."]}
            first, second, queue = "", None, "no_audio"
        else:
            v = verdict(texts[k], first, second, texts[k + 1][0] if k + 1 < len(q) and texts[k + 1] else "", texts[k - 1][-1] if k and texts[k - 1] else "")
            new += check_edges(v, texts[k], fs, r, cache, listen and not failed)
            queue = "wording" if v["status"] == REVIEW else None
            if r["status"] == "review":
                found = [w[0] for w in json.loads(r["words_json"] or "[]")]
                secs = sum(b - a for _, _, a, b in clip_segments(fs, order, r))
                extra = len(norm_words(first)) - len(texts[k])
                v = {**v, "status": REVIEW, "reasons": timing_reasons(len(texts[k]), found, r["confidence"], secs, extra) + v["reasons"]}
                queue = "timing"
        count[v["status"]] += 1
        spelled(v["diffs"], r["text"], first or "")
        rows.append([r["id"], v["status"], first, second, json.dumps(v["diffs"], ensure_ascii=False), json.dumps(v["reasons"], ensure_ascii=False),
                     r["queue"] if sentence and r["queue"] else queue])
    if new:
        save_second(cache)
    with c:
        c.executemany("""INSERT INTO narration(sentence_id,status,transcript,second_transcript,diffs_json,reasons_json,queue,decided_by,decided_at)
            VALUES (?,?,?,?,?,?,?,'auto',datetime('now')) ON CONFLICT(sentence_id) DO UPDATE SET status=excluded.status,transcript=excluded.transcript,
            second_transcript=excluded.second_transcript,diffs_json=excluded.diffs_json,reasons_json=excluded.reasons_json,queue=excluded.queue,
            decided_by='auto',decided_at=excluded.decided_at""", rows)
    return {**count, "listened": new, "error": failed}
