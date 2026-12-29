"""Offline definitions (WordNet) and pronunciation (CMU dictionary as IPA)."""
import re
from functools import lru_cache

from . import config

ARPA = dict(AA="ɑː", AE="æ", AH="ʌ", AO="ɔː", AW="aʊ", AY="aɪ", B="b", CH="tʃ", D="d", DH="ð", EH="ɛ", ER="ɝ", EY="eɪ",
            F="f", G="ɡ", HH="h", IH="ɪ", IY="iː", JH="dʒ", K="k", L="l", M="m", N="n", NG="ŋ", OW="oʊ", OY="ɔɪ", P="p",
            R="ɹ", S="s", SH="ʃ", T="t", TH="θ", UH="ʊ", UW="uː", V="v", W="w", Y="j", Z="z", ZH="ʒ")
ONSETS = {"tʃ", "dʒ"} | {a + b for a in "pbtdkɡfθʃ" for b in "ɹ"} | {a + b for a in "pbkɡfs" for b in "l"} | {
    "sp", "st", "sk", "sm", "sn", "sw", "tw", "kw", "spɹ", "stɹ", "skɹ", "spl", "skw", "hj", "kj", "bj", "pj", "fj", "mj", "vj"}
POS = {"n": "noun", "v": "verb", "a": "adjective", "s": "adjective", "r": "adverb"}


def _us(w):
    """American look-up keys for British spellings; used for look-ups only, never shown as a spelling."""
    yield w
    for a, b in ((r"our", "or"), (r"is(e|ed|es|ing|ation)$", r"iz\1"), (r"yse", "yze"), (r"ll(ed|ing|er)$", r"l\1"),
                 (r"tre$", "ter"), (r"nce$", "nse"), (r"oeuvre", "euver"), (r"ae", "e")):
        x = re.sub(a, b, w)
        if x != w:
            yield x


@lru_cache(maxsize=1)
def _wn():
    import nltk

    nltk.data.path.insert(0, str(config.MODEL_DIR / "nltk"))
    from nltk.corpus import wordnet

    try:
        wordnet.ensure_loaded()
    except LookupError:
        try:
            nltk.download("wordnet", download_dir=str(config.MODEL_DIR / "nltk"), quiet=True)
            wordnet.ensure_loaded()
        except Exception:
            return None
    return wordnet


@lru_cache(maxsize=4000)
def lookup(word: str) -> dict:
    w = re.sub(r"'s?$", "", word.lower().replace("’", "'"))
    out = {"ipa": None, "definitions": []}
    from .learning.validate import _pron

    for k in _us(w):
        p = _pron().get(k)
        if p:
            syms = []  # (symbol, is_vowel, stressed)
            for ph in p[0]:
                m = re.fullmatch(r"([A-Z]+)(\d)?", ph)
                sym = {"AH0": "ə", "ER0": "ɚ"}.get(ph, ARPA[m.group(1)])
                syms.append((sym, bool(m.group(2)), m.group(2) == "1"))
            if sum(v for _, v, _ in syms) > 1:  # mark stress before the onset of the stressed syllable
                k = next((i for i, x in enumerate(syms) if x[2]), 0)
                while k and not syms[k - 1][1]:
                    onset = "".join(x[0] for x in syms[k - 1:next(i for i, x in enumerate(syms) if x[2])])
                    if len(onset) > 1 and onset not in ONSETS and onset != "tʃ":
                        break
                    if onset == "ŋ":
                        break
                    k -= 1
                syms.insert(k, ("ˈ", False, False))
            s = "".join(x[0] for x in syms)
            out["ipa"] = s
            break
    wn = _wn()
    if wn:
        for k in _us(w):
            syn = wn.synsets(k)
            if syn:
                def freq(s):
                    base = {wn.morphy(k, s.pos()) or k, k}
                    return -sum(l.count() for l in s.lemmas() if l.name().lower() in base)
                for s in sorted(syn, key=freq)[:3]:
                    out["definitions"].append({"pos": POS[s.pos()], "text": s.definition()})
                break
    return out
