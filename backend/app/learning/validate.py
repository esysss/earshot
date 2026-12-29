"""Exact answer checking.

An answer is correct only when its word sequence equals the PDF sentence under the active rules.
The edit-distance alignment below only EXPLAINS mistakes; it can never turn a wrong answer right.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from rapidfuzz.distance import DamerauLevenshtein

from ..textnorm import SMALL, number_variants

APOS = str.maketrans({"’": "'", "‘": "'", "ʼ": "'", "`": "'", "´": "'", "“": '"', "”": '"', "„": '"', "«": '"', "»": '"'})
# Numbers such as 14,000 or 25:29 and abbreviations such as a.m. are single tokens.
# Editorial brackets inside a word ([I]n, emergence(y)) stay part of that word.
WORD = re.compile(r"\[[^\W\d_]+\][^\W\d_]+|[^\W\d_]+\([^\W\d_]{1,3}\)|[Pp][Hh]\.\s?[Dd](?![^\W_])|\d+(?:[.,:]\d+)+(?:st|nd|rd|th|s)?|[^\W\d_](?:\.[^\W\d_])+(?![^\W_])|[^\W_]+(?:'[^\W_]+)*'?", re.UNICODE)


@dataclass
class Tok:
    raw: str           # as written (apostrophes straightened)
    lead: str          # punctuation directly before the word
    trail: str         # punctuation after it, up to the next space
    start: int
    end: int
    free_caps: bool = False


def canon(text: str) -> str:
    """Typographic variants a keyboard cannot easily produce are treated as the same character."""
    t = unicodedata.normalize("NFC", text).translate(APOS)
    t = re.sub(r"\s*(?:—|–|--+)\s*", "—", t)
    t = re.sub(r"(?<=\s)-(?=\s)", "—", t).replace(" — ", "—")
    t = re.sub(r"\.\s?\.\s?\.", "…", t)
    t = re.sub(r"[‐‑]", "-", t)
    return re.sub(r"\s+", " ", t).strip()


def tokenize(text: str, small_caps: int = 0) -> list[Tok]:
    t = canon(text)
    toks, pos = [], 0
    ms = []
    for m in WORD.finditer(t):
        w, a, b = m.group(0), m.start(), m.end()
        # A trailing apostrophe is a possessive (boys') only when it does not close a quotation.
        if w.endswith("'"):
            opened = t[:a].count(" '") + (1 if t.startswith("'") else 0) + t[:a].count("—'") + t[:a].count("('")
            if opened or not w[:-1].lower().endswith(("s", "n")):
                w, b = w[:-1], b - 1
        ms.append((w, a, b))
    raw_words = 0
    for i, (w, a, b) in enumerate(ms):
        nxt = ms[i + 1][1] if i + 1 < len(ms) else len(t)
        gap = t[b:nxt]
        # openers in the gap belong to the next word
        k = len(gap)
        while k and gap[k - 1] in "\"'([":
            if gap[k - 1] in "\"'" and (k == len(gap) and nxt == len(t)):
                break
            if gap[k - 1] in "\"'" and k - 2 >= 0 and gap[k - 2] not in " —([\"'":
                break
            if gap[k - 1] in "\"'" and k == 1 and nxt != len(t):
                break
            k -= 1
        toks.append(Tok(w, t[pos:a] if i == 0 else toks_lead, gap[:k].rstrip() if gap[:k].strip() else "", a, b,
                        raw_words < small_caps))
        toks_lead = gap[k:].strip()
        if " " in gap:
            raw_words += 1
        pos = nxt
    return toks


def fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))


@lru_cache(maxsize=1)
def _pron():
    import cmudict

    return cmudict.dict()


def homophones(a: str, b: str) -> bool:
    d = _pron()
    strip = lambda ps: {" ".join(re.sub(r"\d", "", x) for x in p) for p in ps}
    pa, pb = d.get(a.lower()), d.get(b.lower())
    return bool(pa and pb and strip(pa) & strip(pb))


SUFFIX = re.compile(r"(ing|edly|ed|es|s|er|est|ly|'s|d|en|n)$")


def same_stem(a: str, b: str) -> bool:
    a, b = a.lower(), b.lower()
    sa, sb = SUFFIX.sub("", a), SUFFIX.sub("", b)
    if a == b or min(len(sa), len(sb)) < 2:
        return False
    d = _pron()
    known = a in d and b in d
    return known and (sa == sb or sa == b or sb == a or sa.rstrip("e") == sb.rstrip("e"))


class Rules:
    def __init__(self, mode="spelling", punctuation=False, capitalization=False, accents=False):
        strict = mode == "strict"
        self.mode = mode
        self.punct = strict or punctuation
        self.caps = strict or capitalization
        self.accents = strict or accents

    def key(self, w: str, ignore_case=False) -> str:
        if not self.accents:
            w = fold(w)
        if not self.punct:
            w = re.sub(r"[.,:()\[\]\s]", "", w)
        return w if self.caps and not ignore_case else w.lower()


def check(original: str, typed: str, rules: Rules, small_caps: int = 0) -> dict:
    exp = tokenize(original, small_caps)
    got = tokenize(typed)
    notes: list[str] = []
    if rules.mode != "strict":
        got = _accept_number_words(exp, got, notes)

    same = lambda e, g: rules.key(e.raw, e.free_caps) == rules.key(g.raw, e.free_caps)
    words_ok = len(exp) == len(got) and all(same(e, g) for e, g in zip(exp, got))
    ops = [("=", i, i) for i in range(len(exp))] if words_ok else _diff(exp, got, rules)

    items: list[dict] = []   # what to display, in order of the submitted answer
    errors: list[dict] = []
    good = 0
    for op, i, j in ops:
        e = exp[i] if isinstance(i, int) else None
        g = got[j] if isinstance(j, int) else None
        if op == "=":
            it = {"type": "ok", "typed": g.raw, "expected": e.raw}
            if not same(e, g):
                it["type"] = "capitalization"
                errors.append(_err("capitalization", g.raw, e.raw, f"“{g.raw}” should be “{e.raw}”"))
            else:
                good += 1
                if not rules.accents and fold(e.raw) != e.raw and g.raw.lower() != e.raw.lower():
                    notes.append(f"The book writes “{e.raw}” with its accent.")
            if rules.punct:
                pe, pg = (e.lead, e.trail), (g.lead, g.trail)
                if pe != pg:
                    it["punct"] = {"typed": pg, "expected": pe}
                    errors.append(_err("punctuation", g.lead + g.raw + g.trail, e.lead + e.raw + e.trail,
                                       f"Punctuation: write “{e.lead}{e.raw}{e.trail}”"))
            items.append(it)
        elif op == "~":
            kind, msg = _classify(e.raw, g.raw)
            items.append({"type": kind, "typed": g.raw, "expected": e.raw})
            errors.append(_err(kind, g.raw, e.raw, msg))
        elif op == "-":
            items.append({"type": "missing", "typed": "", "expected": e.raw})
            errors.append(_err("missing", "", e.raw, f"“{e.raw}” is missing"))
        elif op == "+":
            items.append({"type": "extra", "typed": g.raw, "expected": ""})
            errors.append(_err("extra", g.raw, "", f"“{g.raw}” is not in the sentence"))
        elif op == "join":      # "alot" for "a lot"
            full = " ".join(x.raw for x in exp[i[0]:i[1]])
            items.append({"type": "spacing", "typed": g.raw, "expected": full})
            errors.append(_err("spacing", g.raw, full, f"“{g.raw}” should be written “{full}”"))
        elif op == "split":     # "any thing" for "anything"
            part = " ".join(x.raw for x in got[j[0]:j[1]])
            items.append({"type": "spacing", "typed": part, "expected": e.raw})
            errors.append(_err("spacing", part, e.raw, f"“{part}” should be written “{e.raw}”"))
    _mark_order(items, errors, rules)

    correct = words_ok and not errors
    if not correct and not errors:  # defensive: never report a wrong answer without a reason
        errors.append(_err("extra", typed, original, "The answer does not match the sentence"))
    denom = max(len(exp), len(got), 1)
    accuracy = 1.0 if correct else min(0.99, good / denom)
    return {"correct": correct, "accuracy": round(accuracy, 4), "items": items, "errors": errors, "notes": sorted(set(notes))}


def _err(t, typed, expected, msg):
    return {"type": t, "typed": typed, "expected": expected, "message": msg}


def _classify(e: str, g: str) -> tuple[str, str]:
    if fold(e).lower() == fold(g).lower():
        return "accent", f"“{g}” needs its accent: “{e}”"
    if e.lower().replace("'", "") == g.lower().replace("'", "") or ("'" in e and "'" in g):
        return "contraction", f"“{g}” should be “{e}”. Check the apostrophe"
    if homophones(e, g):
        return "homophone", f"“{g}” sounds the same, but here it is “{e}”"
    if same_stem(e, g):
        return "form", f"Wrong word form: “{g}” should be “{e}”"
    if e.lower() in SMALL and g.lower() in SMALL:
        return "wrong_word", f"“{g}” should be “{e}”"
    if DamerauLevenshtein.normalized_similarity(e.lower(), g.lower()) >= 0.5:
        return "misspelled", f"“{g}” should be spelled “{e}”"
    return "wrong_word", f"“{g}” should be “{e}”"


def _accept_number_words(exp, got, notes):
    """The narrator says 'twenty-five'; the page prints '25'. Both are accepted in spelling mode."""
    out = list(got)
    for i, e in enumerate(exp):
        if not any(c.isdigit() for c in e.raw) or any(g.raw.lower() == e.raw.lower() for g in out):
            continue
        for v in sorted(number_variants(e.raw), key=len, reverse=True):
            n = len(v)
            k = next((k for k in range(max(0, i - 6), len(out) - n + 1)
                      if tuple(x.raw.lower() for x in out[k:k + n]) == v), None)
            if k is not None:
                out[k:k + n] = [Tok(e.raw, out[k].lead, out[k + n - 1].trail, out[k].start, out[k + n - 1].end)]
                notes.append(f"The book prints this number as “{e.raw}”.")
                break
    return out


def _diff(exp, got, rules):
    n, m = len(exp), len(got)
    ke = [rules.key(e.raw, True) for e in exp]
    kg = [rules.key(g.raw, True) for g in got]

    @lru_cache(maxsize=None)
    def sub(i, j):
        if ke[i] == kg[j]:
            return 0.0
        s = DamerauLevenshtein.normalized_similarity(ke[i], kg[j])
        return 0.35 + (1 - s) if s >= 0.4 else 1.55

    INF = 1e9
    C = [[INF] * (m + 1) for _ in range(n + 1)]
    P: list = [[None] * (m + 1) for _ in range(n + 1)]
    C[0][0] = 0.0
    for i in range(n + 1):
        for j in range(m + 1):
            c = C[i][j]
            if c >= INF:
                continue

            def relax(a, b, cost, op):
                if c + cost < C[a][b] - 1e-9:
                    C[a][b] = c + cost
                    P[a][b] = (i, j, op)
            if i < n and j < m:
                relax(i + 1, j + 1, sub(i, j), "=" if ke[i] == kg[j] else "~")
            if i < n:
                relax(i + 1, j, 1.0, "-")
            if j < m:
                relax(i, j + 1, 1.0, "+")
            for k in (2, 3):
                if j < m and i + k <= n and "".join(ke[i:i + k]) == kg[j]:
                    relax(i + k, j + 1, 0.6, "join")
                if i < n and j + k <= m and "".join(kg[j:j + k]) == ke[i]:
                    relax(i + 1, j + k, 0.6, "split")
    ops, i, j = [], n, m
    while (i, j) != (0, 0):
        a, b, op = P[i][j]
        ops.append({"=": ("=", a, b), "~": ("~", a, b), "-": ("-", a, None), "+": ("+", None, b),
                    "join": ("join", (a, i), b), "split": ("split", a, (b, j))}[op])
        i, j = a, b
    return ops[::-1]


def _mark_order(items, errors, rules):
    """A word that is missing in one place and extra in another was typed in the wrong order."""
    # Adjacent swaps can surface as two substitutions: (a b) typed (b a).
    for x, y in zip(items, items[1:]):
        if x["typed"] and y["typed"] and x["expected"] and rules.key(x["typed"], True) == rules.key(y["expected"], True) \
                and rules.key(y["typed"], True) == rules.key(x["expected"], True) and x["type"] != "ok":
            for it in (x, y):
                errors[:] = [e for e in errors if not (e["typed"] == it["typed"] and e["expected"] == it["expected"])]
                it["type"] = "order"
            errors.append(_err("order", f'{x["typed"]} {y["typed"]}', f'{x["expected"]} {y["expected"]}',
                               f'Word order: “{x["expected"]} {y["expected"]}”'))
    for mi in [x for x in items if x["type"] == "missing"]:
        ex = next((x for x in items if x["type"] == "extra" and rules.key(x["typed"], True) == rules.key(mi["expected"], True)), None)
        if ex:
            ex["type"], mi["type"] = "order", "order_gap"
            for t in (("extra", ex["typed"], ""), ("missing", "", mi["expected"])):
                k = next(i for i, e in enumerate(errors) if (e["type"], e["typed"], e["expected"]) == t)
                errors.pop(k)
            errors.append(_err("order", ex["typed"], mi["expected"], f"“{ex['typed']}” is in the wrong place"))
