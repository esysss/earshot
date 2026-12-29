import pytest
from app.learning.validate import Rules, check, tokenize

S = Rules("strict"); P = Rules("spelling")
SENT = "“Don’t lie,” she said—and they’d believe her."

def types(o, t, r=P, **k):
    x = check(o, t, r, **k); return x["correct"], [e["type"] for e in x["errors"]]

@pytest.mark.parametrize("typed", ["Don't lie, she said - and they'd believe her.", "dont lie", "don't lie she said and they'd believe her", SENT,
                                   "\"Don't lie,\" she said--and they'd believe her."])
def test_spelling_mode(typed):
    assert check(SENT, typed, P)["correct"] == (typed != "dont lie")

def test_strict():
    assert check(SENT, SENT, S)["correct"]
    assert check(SENT, "\"Don't lie,\" she said - and they'd believe her.", S)["correct"]
    assert types(SENT, "“don’t lie,” she said—and they’d believe her.", S) == (False, ["capitalization"])
    assert types(SENT, "“Don’t lie,” she said—and they’d believe her", S) == (False, ["punctuation"])
    assert types(SENT, "“Don’t lie” she said—and they’d believe her.", S) == (False, ["punctuation"])

@pytest.mark.parametrize("typed,kind", [
    ("the consciousness of definately people", "misspelled"),
    ("the consciousness of definitely", "missing"),
    ("the consciousness of definitely the people", "extra"),
    ("consciousness the of definitely people", "order"),
    ("the conscious of definitely people", None)])
def test_errors(typed, kind):
    ok, t = types("The consciousness of definitely people", typed)
    assert not ok and (kind is None or kind in t)

def test_one_typo_in_long_sentence_is_never_accepted():
    o = "The old harbour lights were repaired by nine patient engineers before the winter storms could reach the quiet northern coast again this year"
    for i in range(len(o)):
        if o[i].isalpha():
            t = o[:i] + ("q" if o[i].lower() != "q" else "z") + o[i + 1:]
            assert not check(o, t, P)["correct"], t
        if o[i] != " ":
            t = o[:i] + o[i + 1:]
            assert not check(o, t, P)["correct"], t

def test_kinds():
    assert types("They don't know", "They dont know")[1] == ["contraction"]
    assert types("It is their house", "It is there house")[1] == ["homophone"]
    assert types("He walked home", "He walks home")[1] == ["form"]
    assert types("I have a lot of it", "I have alot of it")[1] == ["spacing"]
    assert types("I know anything", "I know any thing")[1] == ["spacing"]
    assert types("You can not only see", "You only can not see")[0] is False
    assert types("its own", "it's own")[1] == ["contraction"]

def test_british_spelling_is_authoritative():
    assert not check("Good behaviour matters.", "Good behavior matters.", P)["correct"]

def test_numbers():
    r = check("I cut the number to 25 in 2016.", "I cut the number to twenty-five in twenty sixteen", P)
    assert r["correct"] and r["notes"]
    assert not check("I cut the number to 25.", "I cut the number to twenty-four", P)["correct"]
    assert not check("I cut the number to twenty-five.", "I cut the number to twenty-fife", P)["correct"]

def test_accents():
    assert check("Honoré spoke.", "honore spoke", P)["correct"]
    assert types("Honoré spoke.", "honore spoke", Rules("spelling", accents=True)) == (False, ["accent"])

def test_small_caps_do_not_require_capitals():
    assert check("WINTER IS COLDER.", "Winter is colder.", S, small_caps=3)["correct"]
    assert not check("WINTER IS COLDER.", "Winter is colder.", S)["correct"]
    assert not check("WINTER IS COLDER.", "Winter is coldr.", S, small_caps=3)["correct"]

def test_quotes_and_possessive():
    for s in ["He was ‘not okay,’ and left.", "The boys’ toys—all of them—broke.", "“What?” he said. “No!”", "(Yes, really.)",
              "In the ‘Blue Lantern’, the tale…of boats.", "“‘Being’ is good,” I said."]:
        assert check(s, s, S)["correct"] and check(s, s.lower(), P)["correct"], s

def test_empty_and_garbage():
    assert not check("Why?", "", P)["correct"]
    assert not check("Why?", "...", P)["correct"]
    assert not check("Why?", "zzz xxx", P)["correct"]


def test_numbers_and_abbreviations_are_single_words():
    s = "By 9:30 a.m. there were 14,000 people in Matthew 25:29, a 99.9 percentile."
    for a in ("by 9:30 a.m. there were 14,000 people in matthew 25:29 a 99.9 percentile", "by 930 am there were 14000 people in matthew 2529 a 999 percentile",
              "by nine thirty am there were fourteen thousand people in matthew twenty-five twenty-nine a ninety-nine point nine percentile"):
        assert check(s, a, Rules())["correct"], a
    assert check(s, s, Rules("strict"))["correct"]
    assert not check(s, s.replace("14,000", "14000"), Rules("strict"))["correct"]
    assert not check(s, s.replace("14,000", "15,000"), Rules())["correct"]


def test_brackets_inside_words_and_phd():
    r = Rules("spelling")
    for book, typed in [("[I]n the tall ship.", "in the tall ship"), ("Emergency—emergence(y).", "emergency emergencey"),
                        ("He got his Ph.D. Back home, he slept.", "he got his phd back home he slept")]:
        assert check(book, typed, r)["correct"], book
        assert check(book, book, Rules("strict"))["correct"], book
    assert not check("[I]n the tall ship.", "on the tall ship", r)["correct"]


QUOTED = "\u201cDon\u2019t lie,\u201d said Dr. Smith; the well-known man\u2019s truth isn\u2019t naive."
PLAIN = "\"Don't lie,\" said Dr. Smith; the well-known man's truth isn't naive."


@pytest.mark.parametrize("punct", [False, True])
@pytest.mark.parametrize("caps", [False, True])
def test_punctuation_and_capitals_are_independent(punct, caps):
    r = Rules("spelling", punct, caps)
    no_punct = "Don't lie said Dr Smith the well-known man's truth isn't naive"
    assert check(QUOTED, PLAIN, r)["correct"]
    assert check(QUOTED, no_punct, r)["correct"] == (not punct)
    assert check(QUOTED, PLAIN.lower(), r)["correct"] == (not caps)
    assert check(QUOTED, no_punct.lower(), r)["correct"] == (not punct and not caps)
    assert not check(QUOTED, PLAIN.replace("truth", "trueth"), r)["correct"]     # spelling is never optional


@pytest.mark.parametrize("mode", ["spelling", "strict"])
@pytest.mark.parametrize("typed,kind", [
    ("The quick brown fox jumps over the lzay dog.", "misspelled"), ("The quick brown fox jumps over the lazyy dog.", "misspelled"),
    ("The quick brown fox jumps over the lay dog.", None), ("Teh quick brown fox jumps over the lazy dog.", "misspelled"),
    ("The quick brown fox jumps over the the lazy dog.", "extra"), ("The quick brown fox jumps over lazy dog.", "missing"),
    ("The quick brown fox jumps over the lazy dog dog.", "extra"), ("The brown quick fox jumps over the lazy dog.", "order"),
    ("Quick the brown fox jumps over the lazy dog.", None), ("The quick brown fox jumpsover the lazy dog.", "spacing"),
    ("The quick brown fox jumps over the la zy dog.", "spacing"), ("The quick brown fox jump over the lazy dog.", "form"),
    ("The quick brown fox jumps over the lazy", "missing"), ("dog. The quick brown fox jumps over the lazy", None)])
def test_common_typing_mistakes(mode, typed, kind):
    r = check("The quick brown fox jumps over the lazy dog.", typed, Rules(mode))
    assert not r["correct"] and r["errors"] and (kind is None or kind in {e["type"] for e in r["errors"]}), r["errors"]


@pytest.mark.parametrize("typed", ["  the  quick\tbrown fox jumps over the lazy dog  ", "the quick\nbrown fox jumps over the lazy dog"])
def test_stray_spaces_are_harmless(typed):
    assert check("The quick brown fox jumps over the lazy dog.", typed, Rules())["correct"]


def test_one_wrong_letter_in_a_long_sentence_is_rejected():
    s = " ".join(["careful"] * 80) + " words"
    assert not check(s, s.replace("words", "wrods"), Rules())["correct"]


def test_another_small_word_is_not_a_spelling_mistake():
    for typed, want in (("walk to town", "wrong_word"), ("walk intoo town", "misspelled")):
        r = check("walk into town", typed, Rules("spelling"))
        assert not r["correct"] and r["errors"][0]["type"] == want
