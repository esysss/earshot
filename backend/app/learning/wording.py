"""Separates the learner's mistakes from differences between the narrator and the printed page.

The page stays authoritative: an answer in the narrator's words is not accepted as correct. It is reported as a
wording difference instead of a mistake, and is not counted against the learner.
"""
from __future__ import annotations

from ..textnorm import norm_words
from .validate import tokenize

CONTENT = {"misspelled", "contraction", "homophone", "form", "accent", "spacing", "wrong_word", "missing", "extra", "order", "order_gap"}


def _join(ws) -> str:
    return "".join(ws)


def separate(result: dict, original: str, diffs: list[dict]) -> dict:
    """Mark the items of `check()` that are explained by a narration difference.

    Adds result["narration"] (the differences that affected this answer), result["narration_only"] and
    result["unheard"]: expected words that never enter the difficult-word list because they were not spoken as printed.
    """
    result.update(narration=[], narration_only=False, unheard=[])
    if result["correct"] or not diffs:
        return result
    toks, items = tokenize(original), result["items"]
    sizes = [len(norm_words(t.raw)) for t in toks]
    if sum(sizes) != len(norm_words(original)):
        return result
    # Printed-word range covered by each displayed item
    k = pos = 0
    span = []
    for it in items:
        n = len(tokenize(it["expected"])) if it["expected"] else 0
        w = sum(sizes[k:k + n])
        span.append((pos, pos + w))
        k, pos = k + n, pos + w
    if k != len(toks):
        return result
    for d in diffs:
        a, b = d["at"], d["to"]
        inside = [i for i, (x, y) in enumerate(span) if (x < b and y > a) or (x == y and a <= x <= b)]
        if not inside:
            continue
        core = [i for i in inside if span[i][0] != span[i][1]]
        for i in core:
            if items[i]["type"] in CONTENT:
                result["unheard"].append(items[i]["expected"].lower())
        # A typed extra word at the edge may or may not belong to this difference, so both readings are tried.
        lo, hi = (core[0], core[-1]) if core else (inside[0], inside[-1])
        options = [[i for i in inside if l <= i <= r] for l in range(inside[0], lo + 1) for r in range(hi, inside[-1] + 1)]
        if not core:
            options = [inside[x:y] for x in range(len(inside)) for y in range(x + 1, len(inside) + 1)]
        want = _join(norm_words(d["heard"]))
        for zone in options:
            wrong = [i for i in zone if items[i]["type"] in CONTENT]
            if wrong and _join(w for i in zone for w in norm_words(items[i]["typed"])) == want:
                for i in wrong:
                    _forgive(result, items[i])
                result["narration"].append({"printed": d["printed"], "heard": d["heard"], "kind": d["kind"], "sure": d["sure"],
                                            "show_printed": d.get("show_printed"), "show_heard": d.get("show_heard")})
                break
    if result["narration"]:
        fair = [i for i in items if i["type"] != "narration"]
        good = sum(i["type"] == "ok" for i in fair)
        result["accuracy"] = 1.0 if not result["errors"] else round(min(0.99, good / max(1, len(fair))), 4)
        result["narration_only"] = not result["errors"]
    return result


def _forgive(result, item) -> None:
    for e in result["errors"]:
        if (e["typed"], e["expected"]) == (item["typed"], item["expected"]) and e["type"] in CONTENT:
            result["errors"].remove(e)
            break
    item["type"] = "narration"
