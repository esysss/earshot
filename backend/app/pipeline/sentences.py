"""Rule-based sentence segmentation tuned for literary prose. Never alters characters, only slices."""
from __future__ import annotations

import re

ABBREV = {
    "dr", "mr", "mrs", "ms", "prof", "st", "sr", "jr", "vs", "cf", "e.g", "i.e", "etc", "al", "fig", "vol", "no",
    "pp", "p", "ed", "eds", "trans", "rev", "gen", "col", "sgt", "capt", "lt", "mt", "ft", "inc", "ltd", "co",
    "approx", "ch", "a.m", "p.m", "u.s", "u.k", "ph.d", "b.c", "a.d", "op", "cit", "ibid",
}
CLOSERS = "”’\"')]"
OPENERS = "“‘\"'(["
END = re.compile(r"([.!?…]+)([" + re.escape(CLOSERS) + r"]*)(\s+)")


def split_sentences(text: str) -> list[str]:
    out, start = [], 0
    for m in END.finditer(text):
        nxt = text[m.end():m.end() + 2]
        if not nxt:
            continue
        head = nxt[0]
        body = nxt[1:2] if head in OPENERS else head
        if not (body.isupper() or body.isdigit()):
            continue
        if m.group(1) == ".":
            token = re.split(r"[\s—–(\[“‘]", text[start:m.start()])[-1]
            low = token.lower()
            if low in ABBREV and not (low in {"etc", "a.m", "p.m", "b.c", "a.d", "u.s", "u.k", "no", "p", "ed", "co", "al"}
                                      and body.isupper() and low not in {"p", "ed"}):
                continue
            if re.fullmatch(r"[A-Z](\.[A-Z])*", token) and token != "I":  # initials: "J. K. Rowling"
                continue
        piece = text[start:m.end(2)].strip()
        # "“Stop!” He ..." splits; a lone closing fragment or bare number does not.
        if not re.search(r"[A-Za-z]", piece):
            continue
        if out and len(piece.split()) <= 3 and ")" in piece and "(" not in piece:
            out[-1] += " " + piece  # tail of a parenthesis, e.g. "(Isaiah 1:1! KJV)"
        else:
            out.append(piece)
        start = m.end()
    tail = text[start:].strip()
    if tail:
        if out and (not re.search(r"[A-Za-z]", tail) or (len(tail.split()) <= 3 and ")" in tail and "(" not in tail)):
            out[-1] += " " + tail
        else:
            out.append(tail)
    return out
