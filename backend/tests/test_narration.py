import pytest

from app.learning.validate import Rules, check
from app.learning.wording import separate
from app.pipeline import narration as N
from app.textnorm import norm_words as nw


def v(p, a, b, **k):
    r = N.verdict(nw(p), a, b, **k)
    return r["status"], [(d["kind"], d["printed"], d["heard"], d["sure"]) for d in r["diffs"]]


@pytest.mark.parametrize("printed,heard", [
    ("Nonetheless, he left.", "None the less he left"), ("the colour grey", "the color gray"), ("In 1984 we left", "in nineteen eighty four we left"),
    ("a naïve café", "a naive cafe"), ("They realise it", "they realize it"), ("their house", "there house"), ("Mr. Smith", "mister Smith")])
def test_spelling_variants_are_not_differences(printed, heard):
    assert N.compare(nw(printed), nw(heard)) == []


def test_both_recognisers_must_agree():
    p = "He read these pages slowly."
    assert v(p, "He read this book slowly", "He read this book slowly.") == ("differs", [("changed", "these pages", "this book", True)])
    assert v(p, "He read this book slowly", p) == ("match", [])
    assert v(p, "He read this book slowly", "He read the cook slowly")[0] == "review"
    assert v(p, "He read this book slowly", None)[0] == "review"


def test_omitted_and_added_words():
    p = "It was cold and dark."
    assert v(p, "was cold and dark", "was cold and dark") == ("differs", [("omitted", "it", "", True)])
    assert v(p, "It was very cold and dark", "It was very cold and dark") == ("differs", [("added", "", "very", True)])
    assert v(p, "It was cold and dark Then", "It was cold and dark then", next_word="then")[0] == "review"   # the clip runs into the next sentence


def test_misheard_name_is_not_a_difference():
    assert v("Bachofen wrote it", "Bachoffen wrote it", "Bachoffen wrote it")[0] == "match"


def sep(p, typed, heard, sure=True):
    d = [{**x, "sure": sure} for x in N.compare(nw(p), nw(heard))]
    return separate(check(p, typed, Rules()), p, d)


def test_answers_in_the_narrators_words():
    p = "The well-known man read these pages slowly."
    for heard in ("The well known man read this book slowly", "The well known man read these slowly", "The man read these pages slowly",
                  "The well known man read these pages very slowly", "well known man read these pages slowly", "The well known man read these pages slowly indeed"):
        r = sep(p, heard, heard)
        assert not r["correct"] and r["narration_only"], (heard, r["errors"])
        assert sep(p, p, heard)["correct"]
        r = sep(p, heard.replace("man", "mna"), heard)
        assert not r["narration_only"] and [e["type"] for e in r["errors"]] == ["misspelled"], heard
    r = sep(p, "The well known man read these pages quite slowly", "The well known man read these pages very slowly")
    assert not r["narration_only"] and r["errors"]


def test_reasons_are_plain():
    r = N.timing_reasons(9, [2, 3, 4], 0.4, 3, 0)
    assert r[0].startswith("Only 3 of 9") and len(r) == 3


def test_number_writing_is_not_a_difference():
    v = lambda a, b: N.verdict(nw(a), b, b)["status"]
    assert v("More than 50 percent of the lamps", "More than 50% of the lamps") == "match"
    assert v("His lantern (Chapter 4:5) fell", "His lantern Chapter 4.5 fell") == "match"
    assert v("The rate was 40 per 100,000 here", "The rate was forty per hundred thousand here") == "match"
    assert v("More than 50 percent of the lamps", "More than 60% of the lamps") != "match"
    assert v("He sang and danced", "He sang danced") == "differs"


def test_shared_mishearing_goes_to_a_person():
    v = lambda a, b: N.verdict(nw(a), b, b)
    assert v("the Oedipal story", "the eatable story")["status"] == "review"
    assert v("the absolute ruin of it", "the absolute rune of it")["reasons"]
    assert v("the sailors who repair boats", "the sailors who repaired boats")["status"] == "differs"
    assert v("my mom walked by", "my mum walked by")["status"] == "differs"
    assert v("the latter were here", "the latter are here")["status"] == "differs"


def test_written_forms_are_shown():
    text, heard = "“I had not,” he said.", "I'd not, he said."
    d = N.spelled(N.verdict(nw(text), heard, heard)["diffs"], text, heard)
    assert [(x["show_printed"], x["show_heard"]) for x in d] == [("I had", "I'd")]


def test_clip_edges_are_completed_only_by_the_printed_words():
    from app.pipeline.mend import completes
    assert completes(nw("Nonetheless, it holds"), ["none", "the", "less"], ["it", "holds"], True)
    assert completes(nw("Someone might object"), ["some"], ["one", "might"], True)
    assert completes(nw("care for his motorbike."), ["bike"], ["for", "his", "motor"], False)
    assert completes(nw("when he found a CV."), ["v"], ["found", "a", "c"], False)
    assert not completes(nw("That is the model"), ["and"], ["that", "is"], True)
    assert not completes(nw("My dad and I"), ["boats", "and", "harbours"], ["my", "dad"], True)


def test_cut_word_is_not_called_an_omission():
    text = nw("Nonetheless, when they paddled")
    fs = {1: {"sha256": "x" * 64, "path": "", "duration": 99.0}}
    a = {"audio_file_id": 1, "start": 10.0, "end_file_id": 1, "end": 14.0}
    for wide, want in (("rivers. Nonetheless, when they paddled", "review"), ("rivers. When they paddled", "differs")):
        v = N.verdict(text, "when they paddled", "when they paddled")
        N.check_edges(v, text, fs, a, {"edge:" + N.clip_key([("x" * 64, "", 7.0, 13.0)]): wide}, False)
        assert v["status"] == want
