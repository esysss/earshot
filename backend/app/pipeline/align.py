"""Align the PDF (authoritative text) with the narration (authoritative sound).

1. Both sides become normalised word streams. The audio stream spans every file, in sequence.
2. Word n-grams that occur exactly once on each side become anchors; the longest increasing chain
   of anchors is kept, so a repeated or misplaced passage cannot pull text to the wrong time.
3. Between anchors a fuzzy edit-distance alignment matches the remaining words.
4. Sentence edges are then moved into the pause around the sentence using the loudness envelope.

A sentence with weak evidence is flagged for review; it is never silently given a guessed time.
"""
from __future__ import annotations

import bisect
from collections import Counter
from dataclasses import dataclass

import numpy as np
from rapidfuzz.distance import Levenshtein

from ..textnorm import norm_words

OK, REVIEW, UNMATCHED = "aligned", "review", "unmatched"


@dataclass
class AudioWord:
    w: str
    file: int      # index in the sequence
    start: float   # seconds inside the file
    end: float


def audio_stream(files_words: list[list]) -> list[AudioWord]:
    out = []
    for fi, words in enumerate(files_words):
        for text, a, b in words:
            parts = norm_words(text)
            for k, p in enumerate(parts):
                d = (b - a) / len(parts)
                out.append(AudioWord(p, fi, a + k * d, a + (k + 1) * d))
    return out


def _unique_anchors(A: list[str], B: list[str], n: int) -> list[tuple[int, int]]:
    def grams(X):
        c: dict = {}
        for i in range(len(X) - n + 1):
            g = tuple(X[i:i + n])
            c[g] = -1 if g in c else i
        return c
    ga, gb = grams(A), grams(B)
    pairs = sorted((i, gb[g]) for g, i in ga.items() if i >= 0 and gb.get(g, -1) >= 0)
    # longest increasing subsequence on the audio index
    tails, idx, back = [], [], [-1] * len(pairs)
    for k, (_, j) in enumerate(pairs):
        p = bisect.bisect_left(tails, j)
        if p == len(tails):
            tails.append(j)
            idx.append(k)
        else:
            tails[p] = j
            idx[p] = k
        back[k] = idx[p - 1] if p else -1
    chain, k = [], idx[-1] if idx else -1
    while k >= 0:
        chain.append(pairs[k])
        k = back[k]
    return chain[::-1]


def _sim(a: str, b: str) -> float:
    if a == b:
        return 1.0
    if min(len(a), len(b)) < 3:
        return 0.0
    s = Levenshtein.normalized_similarity(a, b)
    return s if s >= 0.6 else 0.0


def _dp(A, B, a0, a1, b0, b1, out):
    n, m = a1 - a0, b1 - b0
    S = np.zeros((n + 1, m + 1), np.float32)
    T = np.zeros((n + 1, m + 1), np.int8)
    for i in range(1, n + 1):
        wa = A[a0 + i - 1]
        for j in range(1, m + 1):
            s = _sim(wa, B[b0 + j - 1])
            best, t = S[i - 1, j], 1
            if S[i, j - 1] > best:
                best, t = S[i, j - 1], 2
            if s > 0 and S[i - 1, j - 1] + s > best + 1e-6:
                best, t = S[i - 1, j - 1] + s, 3
            S[i, j], T[i, j] = best, t
    i, j = n, m
    while i and j:
        t = T[i, j]
        if t == 3:
            out[a0 + i - 1] = (b0 + j - 1, _sim(A[a0 + i - 1], B[b0 + j - 1]))
            i, j = i - 1, j - 1
        elif t == 1:
            i -= 1
        else:
            j -= 1


def match_words(A: list[str], B: list[str]) -> list[tuple[int, float] | None]:
    """For each PDF word: (audio word index, similarity) or None."""
    out: list = [None] * len(A)

    def solve(a0, a1, b0, b1, n):
        if a0 >= a1 or b0 >= b1:
            return
        if (a1 - a0) * (b1 - b0) <= 40000:
            _dp(A, B, a0, a1, b0, b1, out)
            return
        while n >= 2:
            chain = _unique_anchors(A[a0:a1], B[b0:b1], n)
            if chain:
                break
            n -= 1
        else:
            return  # large region with nothing in common: leave unmatched, will be reported
        pa, pb = a0, b0
        for i, j in chain:
            i, j = i + a0, j + b0
            if i < pa or j < pb:
                # overlapping n-grams: extend only the new tail
                for k in range(n):
                    if i + k >= pa and j + k >= pb and i + k - pa == j + k - pb:
                        out[i + k] = (j + k, 1.0)
                        pa, pb = i + k + 1, j + k + 1
                continue
            solve(pa, i, pb, j, n if (i - pa) < (a1 - a0) else n - 1)
            for k in range(n):
                out[i + k] = (j + k, 1.0)
            pa, pb = i + n, j + n
        solve(pa, a1, pb, b1, n if (a1 - pa) < (a1 - a0) else n - 1)

    solve(0, len(A), 0, len(B), 5)
    return out


def drop_strays(m: list, B: list[AudioWord]) -> None:
    """Remove isolated matches that sit far away from their neighbours (common words like 'the')."""
    idx = [i for i, x in enumerate(m) if x]
    stray = []
    for k, i in enumerate(idx):
        near = [idx[q] for q in range(max(0, k - 3), min(len(idx), k + 4)) if q != k]
        ok = sum(1 for q in near if abs((m[q][0] - m[i][0]) - (q - i)) <= 12)
        if near and ok == 0:
            stray.append(i)
    for i in stray:
        m[i] = None


class Edges:
    """Finds natural cut points from a 10 ms loudness envelope."""

    def __init__(self, envs: list[np.ndarray]):
        self.envs = [np.convolve(e, np.ones(3) / 3, mode="same") for e in envs]
        self.speech = [float(np.percentile(e, 70)) for e in self.envs]
        self.floor = [float(np.percentile(e, 5)) for e in self.envs]

    def threshold(self, f):
        return self.floor[f] + 0.35 * (self.speech[f] - self.floor[f])

    def quietest(self, f: int, a: float, b: float) -> float:
        """Centre of the longest pause inside [a, b]; the quietest instant when there is no pause."""
        e = self.envs[f]
        i, j = max(0, int(a * 100)), min(len(e), int(b * 100) + 1)
        if j - i < 2:
            return (a + b) / 2
        w = e[i:j]
        q = w < self.threshold(f)
        best, run = (0, 0), 0
        for k, v in enumerate(q):
            run = run + 1 if v else 0
            if run > best[0]:
                best = (run, k)
        if best[0] >= 6:
            return (i + best[1] - best[0] / 2) / 100
        return (i + int(np.argmin(w))) / 100

    def onset(self, f: int, cut: float, t: float) -> float:
        """Latest silent instant before speech begins, between `cut` and the first word."""
        e, th = self.envs[f], self.threshold(f)
        i = int(cut * 100)
        lim = max(i, int(t * 100) + 10)
        k = i
        while k < min(lim, len(e)) and e[k] < th:
            k += 1
        return max(cut, k / 100 - 0.12)

    def offset(self, f: int, t: float, cut: float) -> float:
        """End of speech after the last word started, not later than `cut`."""
        e, th = self.envs[f], self.threshold(f)
        k, end = min(int(cut * 100), len(e)) - 1, int(t * 100)
        while k > end and e[k] < th:
            k -= 1
        return min(cut, k / 100 + 0.18)


def align(sentences: list[dict], files_words: list[list], envs: list[np.ndarray], durations: list[float]) -> dict:
    """`sentences`: dicts with 'text', in book order. Returns per-sentence timing plus coverage evidence."""
    B = audio_stream(files_words)
    Bw = [w.w for w in B]
    A, owner, spans = [], [], []
    for si, s in enumerate(sentences):
        w = norm_words(s["text"])
        spans.append((len(A), len(A) + len(w)))
        A += w
        owner += [si] * len(w)
    m = match_words(A, Bw)
    drop_strays(m, B)
    edges = Edges(envs)
    res = []
    for (a, b) in spans:
        hit = [(i, *m[i]) for i in range(a, b) if m[i]]
        n = b - a
        if not hit or n == 0:
            res.append({"status": UNMATCHED, "confidence": 0.0, "first": None, "last": None})
            continue
        j0, j1 = hit[0][1], hit[-1][1]
        lead, trail = hit[0][0] - a, b - 1 - hit[-1][0]
        spoken = j1 - j0 + 1
        cover = sum(h[2] for h in hit) / n
        # narration words inside the sentence that are not in the PDF lower the score as well
        extra = max(0, spoken - (n - lead - trail)) / max(spoken, 1)
        conf = cover * (1 - 0.5 * extra)
        if lead:
            conf -= 0.08
        if trail:
            conf -= 0.08
        res.append({"first": j0, "last": j1, "lead": lead, "trail": trail, "confidence": max(0.0, round(conf, 3)),
                    "cover": round(cover, 3), "extra": round(extra, 3)})

    # Neighbouring matches bound each sentence; edges are placed in the pause between them.
    for i, r in enumerate(res):
        if r["first"] is None:
            continue
        r["prev"] = next((res[k]["last"] for k in range(i - 1, max(-1, i - 6), -1) if res[k]["first"] is not None), None)
        r["next"] = next((res[k]["first"] for k in range(i + 1, min(len(res), i + 6)) if res[k]["first"] is not None), None)

    out = []
    for i, r in enumerate(res):
        if r["first"] is None:
            out.append(dict(status=UNMATCHED, confidence=0.0, segments=[], words=[]))
            continue
        # Unmatched words at an edge are still spoken: include the audio words sitting between the neighbours.
        lo = 0 if r["prev"] is None else r["prev"] + 1
        hi = len(B) - 1 if r["next"] is None else r["next"] - 1
        j0 = max(lo, r["first"] - r["lead"]) if r["lead"] else r["first"]
        j1 = min(hi, r["last"] + r["trail"]) if r["trail"] else r["last"]
        j0, j1 = min(j0, r["first"]), max(j1, r["last"])
        f0, f1 = B[j0].file, B[j1].file
        before = B[j0 - 1] if j0 and B[j0 - 1].file == f0 else None
        after = B[j1 + 1] if j1 + 1 < len(B) and B[j1 + 1].file == f1 else None
        t0, t1 = B[j0].start, B[j1].start
        lo_t = max(before.start + 0.05, t0 - 1.5) if before else max(0.0, t0 - 1.5)
        cut0 = edges.quietest(f0, lo_t, t0 + 0.08)
        start = edges.onset(f0, cut0, t0)
        if after:
            cut1 = edges.quietest(f1, t1 + 0.05, min(after.start + 0.08, B[j1].end + 2.5))
        else:
            cut1 = min(durations[f1], B[j1].end + 1.5)
        end = edges.offset(f1, t1, max(cut1, t1 + 0.12))
        if f0 == f1:
            segs = [[f0, round(start, 2), round(max(end, start + 0.2), 2)]]
        else:
            segs = [[f0, round(start, 2), durations[f0]]]
            segs += [[f, 0.0, durations[f]] for f in range(f0 + 1, f1)]
            segs.append([f1, 0.0, round(end, 2)])
        dur = sum(s[2] - s[1] for s in segs)
        n = spans[i][1] - spans[i][0]
        conf = r["confidence"]
        rate = n / max(dur, 0.1)
        if rate > 7 or (rate < 0.7 and dur > 4):  # impossible speaking rate
            conf = min(conf, 0.5)
        status = OK if conf >= 0.8 else REVIEW if conf >= 0.35 else UNMATCHED
        # A very short sentence needs exact evidence.
        if n <= 2 and r["cover"] < 0.99:
            status = REVIEW if conf >= 0.35 else UNMATCHED
        words = [[k - spans[i][0], B[m[k][0]].file, round(B[m[k][0]].start, 2), round(B[m[k][0]].end, 2)]
                 for k in range(*spans[i]) if m[k]]
        out.append(dict(status=status, confidence=round(conf, 3), segments=segs, words=words))
    return {"sentences": out, "coverage": coverage(A, owner, m, B, Bw, files_words)}


def coverage(A, owner, m, B, Bw, files_words) -> dict:
    """Evidence for order, gaps and duplicates."""
    used = np.zeros(len(B), bool)
    for x in m:
        if x:
            used[x[0]] = True
    grams = Counter(tuple(A[i:i + 5]) for i in range(len(A) - 4))
    # Narration that matches nothing at this point in the book
    audio_only, i = [], 0
    while i < len(B):
        if used[i]:
            i += 1
            continue
        j, last, hits = i, i, 0
        while j < len(B) and hits < 4:
            if used[j]:
                hits += 1
            else:
                last, hits = j, 0
            j += 1
        n = last - i + 1
        if n >= 15:
            g = [tuple(Bw[k:k + 5]) for k in range(i, last - 3)]
            rep = sum(1 for x in g if x in grams) / max(1, len(g))
            audio_only.append({"file": B[i].file, "start": round(B[i].start, 1), "end_file": B[last].file,
                               "end": round(B[last].end, 1), "words": n, "excerpt": " ".join(Bw[i:i + 18]),
                               "kind": "duplicate" if rep > 0.6 else "not_in_pdf"})
        i = last + 1
    pdf_only, i = [], 0
    while i < len(A):
        if m[i]:
            i += 1
            continue
        j, last, hits = i, i, 0
        while j < len(A) and hits < 4:
            if m[j]:
                hits += 1
            else:
                last, hits = j, 0
            j += 1
        if last - i + 1 >= 15:
            pdf_only.append({"from": owner[i], "to": owner[last], "words": last - i + 1, "excerpt": " ".join(A[i:i + 18])})
        i = last + 1
    # Independent sequence check: where in the book does each file's own text fall?
    order = []
    for fi in range(len(files_words)):
        pos = [k for k, x in enumerate(m) if x and B[x[0]].file == fi]
        total = sum(1 for b in B if b.file == fi)
        order.append({"file": fi, "words": total, "matched": len(pos), "pdf_from": pos[0] if pos else None,
                      "pdf_to": pos[-1] if pos else None})
    return {"audio_only": audio_only, "pdf_only": pdf_only, "files": order,
            "pdf_words": len(A), "pdf_matched": sum(1 for x in m if x), "audio_words": len(B),
            "audio_matched": int(used.sum())}


def content_order(files_words: list[list], sentences: list[dict]) -> list[float | None]:
    """Median book position of each file from unique 5-grams, computed without assuming any file order."""
    A = [w for s in sentences for w in norm_words(s["text"])]
    pos: dict = {}
    for i in range(len(A) - 4):
        g = tuple(A[i:i + 5])
        pos[g] = -1 if g in pos else i
    out = []
    for words in files_words:
        w = [p for t, *_ in words for p in norm_words(t)]
        hits = [pos[g] for k in range(len(w) - 4) if (g := tuple(w[k:k + 5])) in pos and pos[g] >= 0]
        out.append(float(np.median(hits)) if len(hits) >= 20 else None)
    return out
