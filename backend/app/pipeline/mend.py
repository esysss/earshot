"""Repair clip edges that cut a word in two.

The matcher pairs one printed word with one spoken word. "Nonetheless" spoken as "none the less" is therefore only
partly matched, and the clip would begin at "less". Here an edge moves only when the words left over between two
neighbouring clips complete the printed words exactly. Anything else is left alone and stays visible for review.
"""
from __future__ import annotations

from ..textnorm import norm_words
from .narration import book_audio, same


def completes(printed: list[str], loose: list[str], kept: list[str], head: bool) -> bool:
    """Do the loose words plus up to three words inside the clip spell the first (or last) printed words?"""
    for k in range(0, 4):
        if k > len(kept):
            break
        spoken = loose + kept[:k] if head else kept[len(kept) - k:] + loose
        for m in range(1, min(len(spoken), len(printed)) + 1):
            # The words inside the clip must not already account for the printed ones.
            if k and same(printed[:m] if head else printed[-m:], kept[:k] if head else kept[len(kept) - k:]):
                continue
            if same(printed[:m] if head else printed[-m:], spoken):
                return True
    return False


def mend(c, book: int) -> list[tuple[int, str]]:
    fs, _, words = book_audio(c, book)
    rows = [dict(r) for r in c.execute("""SELECT s.id,s.text,s.chapter_id,a.audio_file_id f0,a.start,a.end_file_id f1,a."end",
        CASE WHEN n.decided_by='user' THEN 'verified' ELSE a.status END status
        FROM sentences s JOIN chapters ch ON ch.id=s.chapter_id AND ch.included=1 JOIN sentence_audio a ON a.sentence_id=s.id LEFT JOIN narration n ON n.sentence_id=s.id
        WHERE ch.book_id=? AND a.audio_file_id IS NOT NULL ORDER BY s.position""", [book])]
    at = {f: 0 for f in fs}
    moved = []
    for p, r in zip(rows, rows[1:]):
        f = r["f0"]
        if p["f1"] != f or p["chapter_id"] != r["chapter_id"] or f not in fs or words[f] is None or r["start"] - p["end"] < 0.1:
            continue
        W = words[f]
        i = at[f]
        while i < len(W) and W[i][1] < p["end"] - 0.02:
            i += 1
        at[f] = i
        j = i
        while j < len(W) and W[j][1] < r["start"] - 0.05:
            j += 1
        if i == j:
            continue
        norm = lambda ws: [x for w in ws for x in norm_words(w[0])]
        loose = norm(W[i:j])
        if not loose or len(loose) > 6:
            continue
        inside = norm(w for w in W[j:j + 4] if r["f1"] != f or w[1] < r["end"])
        before = norm(w for w in W[max(0, i - 4):i] if p["f0"] != f or w[1] >= p["start"] - 0.05)
        if r["status"] != "verified" and completes(norm_words(r["text"]), loose, inside, True):
            r["start"] = round(max(p["end"], W[i][1] - 0.15), 2)
            c.execute("UPDATE sentence_audio SET start=? WHERE sentence_id=?", [r["start"], r["id"]])
            moved.append((r["id"], "start"))
        elif p["status"] != "verified" and completes(norm_words(p["text"]), loose, before, False):
            p["end"] = round(min(r["start"], W[j - 1][2] + 0.3), 2)
            c.execute('UPDATE sentence_audio SET "end"=? WHERE sentence_id=?', [p["end"], p["id"]])
            moved.append((p["id"], "end"))
    return moved
