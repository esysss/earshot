import random

import numpy as np

from app.pipeline.align import UNMATCHED, align, content_order

random.seed(7)
VOCAB = ["".join(random.choices("bcdfglmnprst", k=1)[0] + random.choice("aeiou") for _ in range(random.randint(2, 4))) for _ in range(900)]
SENTS = [{"text": " ".join(random.choices(VOCAB, k=random.randint(4, 18))).capitalize() + "."} for _ in range(120)]


def speak(sentences, split=(), typo=0.0, skip=()):
    """Synthetic narration: 0.4 s per word, 0.8 s pauses, cut into files before the given sentences."""
    files, envs, truth, cur, t = [], [], {}, [], 0.5

    def close():
        e = np.full(int((t + 1) * 100), -60.0)
        for _, a, b in cur:
            e[int(a * 100): int(b * 100)] = -20
        files.append(cur)
        envs.append(e)
    for i, s in enumerate(sentences):
        if i in split:
            close()
            cur, t = [], 0.5
        if i in skip:
            continue
        a = t
        for w in s["text"].rstrip(".").split():
            w = w[:-1] + "x" if random.random() < typo else w
            cur.append([w, round(t, 2), round(t + 0.38, 2)])
            t += 0.4
        truth[i] = (len(files), a, t)
        t += 0.8
    close()
    return files, envs, [len(e) / 100 for e in envs], truth


def test_times_match_across_files_and_recogniser_errors():
    words, envs, dur, truth = speak(SENTS, split=(40, 77), typo=0.08)
    r = align(SENTS, words, envs, dur)["sentences"]
    ok = 0
    for i, (f, a, b) in truth.items():
        seg = r[i]["segments"]
        if r[i]["status"] == "aligned":
            assert seg[0][0] == f and abs(seg[0][1] - a) < 0.5 and abs(seg[-1][2] - b) < 0.6
            ok += 1
    assert ok > 80


def test_missing_narration_is_never_given_a_time():
    words, envs, dur, _ = speak(SENTS, skip=(50, 51, 52))
    r = align(SENTS, words, envs, dur)
    assert all(r["sentences"][i]["status"] == UNMATCHED for i in (50, 51, 52))
    assert r["sentences"][49]["status"] == r["sentences"][53]["status"] == "aligned"
    assert len(r["coverage"]["pdf_only"]) == 1


def test_repeated_narration_is_reported():
    again = SENTS[:60] + SENTS[55:]   # five sentences spoken twice
    words, envs, dur, _ = speak(again)
    kinds = [g["kind"] for g in align(SENTS, words, envs, dur)["coverage"]["audio_only"]]
    assert "duplicate" in kinds


def test_file_order_comes_from_the_spoken_text():
    words, *_ = speak(SENTS, split=(40, 80))
    pos = content_order([words[2], words[0], words[1]], SENTS)
    assert pos[1] < pos[2] < pos[0]


def test_spoken_variants_and_footnote_over_page_break(tmp_path):
    import pymupdf
    from app.pipeline.pdf import extract
    from app.textnorm import norm_words
    assert norm_words("OK. Hah!") == norm_words("Okay. Ha!")
    d = pymupdf.open()
    p = d.new_page()
    for k in range(20):
        p.insert_text((77, 90 + k * 18), "This is a plain line of the running text of the book.", fontsize=15)
    p.insert_text((77, 700), "*1", fontsize=8.7)
    p.insert_text((90, 700), "A note that begins on this page and", fontsize=11.2)
    q = d.new_page()
    q.insert_text((77, 80), "continues over here secretly.", fontsize=11.2)
    q.insert_text((92, 120), "Then the story goes on.", fontsize=15)
    d.save(tmp_path / "n.pdf")
    text = repr(extract(tmp_path / "n.pdf")["chapters"])
    assert "secretly" not in text and "Then the story goes on." in text
