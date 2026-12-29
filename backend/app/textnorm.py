"""Shared word normalisation for alignment (lenient) and number variants."""
from __future__ import annotations

import re
from functools import lru_cache

from num2words import num2words

APOS = re.compile(r"[’‘ʼ`´]")
SPLIT = re.compile(r"[\s\-‐‑–—/…]+")


# Same sound, different spelling between print and speech recognition. Used for matching only.
SPOKEN = {"ok": "okay", "hah": "ha", "em": "them"}


@lru_cache(maxsize=50000)
def number_words(tok: str) -> tuple[str, ...]:
    """Most likely spoken form of a token made of digits: '1984' -> nineteen eighty-four."""
    v = number_variants(tok)
    return v[0] if v else (tok,)


@lru_cache(maxsize=50000)
def number_variants(tok: str) -> tuple[tuple[str, ...], ...]:
    t = tok.lower().replace(",", "").strip("$£€%")
    if m := re.fullmatch(r"(\d+):(\d+)", t):      # verses and times: 25:29, 9:30
        return tuple(a + b for a in number_variants(m.group(1)) for b in number_variants(m.group(2)))
    if m := re.fullmatch(r"(\d+)\.(\d+)", t):    # 99.9
        return tuple(a + ("point",) + tuple(num2words(int(d)) for d in m.group(2)) for a in number_variants(m.group(1)))
    m = re.fullmatch(r"(\d+)(st|nd|rd|th|s)?", t)
    if not m or len(m.group(1)) > 12:
        return ()
    n, suf = int(m.group(1)), m.group(2)
    outs = []
    if suf in ("st", "nd", "rd", "th"):
        outs.append(num2words(n, to="ordinal"))
    elif suf == "s":
        base = num2words(n, to="year") if n >= 1000 else num2words(n)
        outs.append(re.sub(r"y$", "ies", base) if base.endswith("y") else base + "s")
    else:
        if 1100 <= n <= 2099 and "," not in tok:
            outs.append(num2words(n, to="year"))
        outs.append(num2words(n))
        if 100 <= n < 1000 and "," not in tok:
            outs.append(f"{num2words(n // 100)} {num2words(n % 100)}")
    seen = []
    for o in outs:
        for form in (o, o.replace(" and ", " ")):
            w = tuple(re.sub(r"[,]", "", form).replace("-", " ").split())
            if w not in seen:
                seen.append(w)
    return tuple(seen)


def norm_words(text: str) -> list[str]:
    """Lower-case words without punctuation; digits spelled out; hyphenated compounds split."""
    out = []
    for raw in SPLIT.split(APOS.sub("'", text.lower())):
        for part in re.split(r"[:]", raw):
            if d := re.search(r"\d+\.\d+", part):
                out.extend(number_words(d.group(0)))
                continue
            w = re.sub(r"[^\w']", "", part).strip("'_").replace("_", "")
            if not w:
                continue
            if any(c.isdigit() for c in w):
                out.extend(number_words(w))
            else:
                w = w.replace("'", "")
                out.append(SPOKEN.get(w, w))
    return out


# Everyday grammatical words: writing one for another is a different word, not a misspelling.
SMALL = set("""a an the this that these those and or but in on at to of for from with by into onto upon off out up down over under as if than then so i you he she it we they
me him her us them my your his its our their is are was were be been being am has have had do does did can could will would shall
should may might must not no im mom mum mommy mummy
id ive ill youre youve theyre weve thats theres hes shes dont didnt doesnt cant isnt wasnt""".split())
