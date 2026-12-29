import json

import pytest
from fastapi.testclient import TestClient

from app import db, jobs, main

TEXT = ["The serpent’s wisdom, he said, was necessary.", "Order and chaos are eternal.", "Walk tall."]
DAY = "2026-03-01"


@pytest.fixture()
def api(monkeypatch):
    monkeypatch.setattr(jobs, "start", lambda: None)
    with TestClient(main.app) as c:
        with db.tx() as t:
            b = t.execute("INSERT INTO books(user_id,title,status) VALUES (1,'T','ready')").lastrowid
            ch = t.execute("INSERT INTO chapters(book_id,position,title) VALUES (?,0,'One')", [b]).lastrowid
            f = t.execute("INSERT INTO audio_files(book_id,filename,path,sha256,seq,duration) VALUES (?,'a.m4b','/none','x',1,100)", [b]).lastrowid
            ids = []
            for i, x in enumerate(TEXT):
                s = t.execute("INSERT INTO sentences(book_id,chapter_id,position,text,original_text,word_count) VALUES (?,?,?,?,?,?)", [b, ch, i, x, x, len(x.split())]).lastrowid
                t.execute("INSERT INTO sentence_audio VALUES (?,?,?,?,?,1,'aligned','[]',NULL)", [s, f, i * 5, f, i * 5 + 4])
                ids.append(s)
        c.book, c.chapter, c.file, c.ids = b, ch, f, ids
        c.put("/api/settings", json={"mode": "spelling", "max_attempts": 0})
        yield c


def begin(c, mode="chapter"):
    return c.post("/api/practice/start", json={"book_id": c.book, "chapter_id": c.chapter, "mode": mode}).json()


def answer(c, sid, typed, n=1, day=DAY):
    return c.post("/api/practice/submit", json={"sentence_id": sid, "typed": typed, "attempt_no": n, "local_date": day, "duration_ms": 4000}).json()


def test_text_is_hidden_until_submission(api):
    seen = json.dumps(begin(api)) + json.dumps(api.get(f"/api/practice/item/{api.ids[0]}").json()) + json.dumps(api.get(f"/api/books/{api.book}/chapters").json())
    assert "serpent" not in seen and "wisdom" not in seen


def test_mistake_retry_vocabulary_and_schedule(api):
    r = answer(api, api.ids[0], "the serpents wisdom he said was neccessary")
    assert not r["correct"] and {e["type"] for e in r["errors"]} == {"contraction", "misspelled"}
    words = api.get(f"/api/books/{api.book}/vocabulary?today={DAY}").json()
    assert "necessary" in {w["word_key"] for w in words} and all(w["due"] for w in words)
    assert answer(api, api.ids[0], "the serpent's wisdom he said was necessary", 2)["correct"]
    v = next(w for w in words if w["word_key"] == "necessary")
    r = api.post(f"/api/vocabulary/{v['id']}/review", json={"typed": "necessary", "duration_ms": 3000, "local_date": DAY}).json()
    assert r["correct"] and r["due_date"] > DAY
    r = api.post(f"/api/vocabulary/{v['id']}/review", json={"typed": "neccessary", "duration_ms": 3000, "local_date": DAY}).json()
    assert not r["correct"]


def test_position_and_draft_survive(api):
    assert begin(api)["index"] == 0
    answer(api, api.ids[0], TEXT[0])
    api.post("/api/practice/position", json={"sentence_id": api.ids[1], "draft": "Order and"})
    r = begin(api)
    assert (r["index"], r["draft"]) == (1, "Order and")
    assert r["queue"][0]["status"] == "completed"


def test_unmatched_is_not_playable_until_timed_by_hand(api):
    with db.tx() as c:
        c.execute("UPDATE sentence_audio SET status='unmatched',audio_file_id=NULL WHERE sentence_id=?", [api.ids[1]])
    assert api.ids[1] not in [q["id"] for q in begin(api)["queue"]]
    assert api.put(f"/api/sentences/{api.ids[1]}/timing", json={"file_id": api.file, "start": 95, "end": 140}).status_code == 422
    assert api.put(f"/api/sentences/{api.ids[1]}/timing", json={"file_id": api.file, "start": 5, "end": 9}).status_code == 200
    assert api.ids[1] in [q["id"] for q in begin(api)["queue"]]


def test_attempt_limit_and_stats(api):
    api.put("/api/settings", json={"max_attempts": 2})
    assert not answer(api, api.ids[2], "wolk tall")["out_of_tries"]
    assert answer(api, api.ids[2], "wolk tall", 2)["out_of_tries"]
    answer(api, api.ids[1], TEXT[1], day="2026-02-28")
    answer(api, api.ids[0], TEXT[0])
    s = api.get(f"/api/stats?today={DAY}&book_id={api.book}").json()
    assert (s["completed"], s["streak"], s["today"], s["words"][0]["word_key"], s["words"][0]["n"]) == (2, 2, 1, "walk", 2)
    assert api.ids[2] in [q["id"] for q in begin(api, "mistakes")["queue"]]


def test_upload_is_chunked_checked_and_private(api):
    b = api.post("/api/books", json={"title": "U"}).json()["id"]
    up = lambda name, off, tot, data: api.post(f"/api/books/{b}/upload?filename={name}&offset={off}&total={tot}", content=data)
    assert up("x.exe", 0, 1, b"x").status_code == 415
    assert up("fake.pdf", 0, 5, b"hello").status_code == 415
    assert not up("p-01.m4b", 0, 6, b"abc").json()["done"]
    assert up("p-01.m4b", 1, 6, b"zz").json()["received"] == 3   # client is told where to resume
    assert up("p-01.m4b", 3, 6, b"def").json()["done"]
    assert up("p-02.m4b", 0, 6, b"abcdef").json()["duplicate_of"] == "p-01.m4b"
    assert up("../../evil.m4b", 0, 3, b"evl").json()["done"]
    assert not (main.config.MEDIA_DIR.parent / "evil.m4b").exists()
    assert api.get(f"/media/{b}/p-01.m4b").status_code == 404


def test_access_code(api, monkeypatch):
    monkeypatch.setattr(main.config, "ACCESS_TOKEN", "secret")
    assert api.get("/api/books").status_code == 401
    assert api.get("/api/books", headers={"X-Earshot-Token": "secret"}).status_code == 200


def spoken(api, k, diffs, status="differs", transcript="x", queue=None):
    with db.tx() as t:
        t.execute("INSERT OR REPLACE INTO narration(sentence_id,status,transcript,diffs_json,queue) VALUES (?,?,?,?,?)", [api.ids[k], status, transcript, json.dumps(diffs), queue])


CHANGED = [{"kind": "changed", "at": 1, "to": 3, "printed": "and chaos", "heard": "or disorder", "sure": True}]


def test_narrator_wording_is_not_a_mistake_but_the_page_decides(api):
    spoken(api, 1, CHANGED, transcript="Order or disorder are eternal.")
    i = api.get(f"/api/practice/item/{api.ids[1]}").json()
    assert i["wording"] == {"status": "differs", "omitted": 0, "added": 0, "changed": 1}
    assert "disorder" not in json.dumps(i) and "chaos" not in json.dumps(i)
    r = answer(api, api.ids[1], "order or disorder are eternal")
    assert not r["correct"] and r["narration_only"] and not r["errors"] and r["accuracy"] == 1
    assert r["spoken"]["text"].startswith("Order or disorder") and r["text"] == TEXT[1]
    with db.tx() as c:
        for t in ("attempts", "spelling_errors", "vocabulary", "sentence_progress"):
            assert c.execute(f"SELECT COUNT(*) FROM {t} WHERE sentence_id=?", [api.ids[1]]).fetchone()[0] == 0, t
    assert answer(api, api.ids[1], TEXT[1])["correct"]
    assert api.get(f"/api/stats?today={DAY}&book_id={api.book}").json()["first_try"] == 1


def test_own_mistakes_still_count_beside_a_wording_difference(api):
    spoken(api, 1, CHANGED)
    r = answer(api, api.ids[1], "order or disorder are eturnal")
    assert not r["correct"] and not r["narration_only"] and [e["type"] for e in r["errors"]] == ["misspelled"] and len(r["narration"]) == 1
    with db.tx() as c:
        assert [x[0] for x in c.execute("SELECT word_key FROM vocabulary WHERE sentence_id=?", [api.ids[1]])] == ["eternal"]


def test_words_never_spoken_do_not_become_difficult_words(api):
    spoken(api, 1, [{"kind": "changed", "at": 2, "to": 3, "printed": "chaos", "heard": "cows", "sure": False}], "review")
    r = answer(api, api.ids[1], "order and choas are eternal")
    assert not r["correct"] and r["errors"]
    with db.tx() as c:
        assert not c.execute("SELECT 1 FROM vocabulary WHERE sentence_id=?", [api.ids[1]]).fetchone()


def test_review_queue_approve_and_reopen(api):
    with db.tx() as c:
        c.execute("UPDATE sentence_audio SET status='review',confidence=0.6 WHERE sentence_id=?", [api.ids[0]])
    spoken(api, 0, [], "review", queue="timing")
    q = api.get(f"/api/books/{api.book}/review").json()
    assert q["queues"]["timing"] == [api.ids[0]]
    d = api.get(f"/api/sentences/{api.ids[0]}/review").json()
    assert (d["confidence"], d["chapter"], d["text"]) == (0.6, "One", TEXT[0]) and d["after"]["text"] == TEXT[1]
    t = {"file_id": api.file, "start": 1, "end": 3}
    assert api.post(f"/api/sentences/{api.ids[0]}/approve", json={"result": "differs", "transcript": TEXT[0].upper(), "timing": t}).status_code == 422
    assert api.get(f"/api/sentences/{api.ids[0]}/review").json()["status"] == "review"
    assert api.post(f"/api/sentences/{api.ids[0]}/approve", json={"result": "match", "timing": {**t, "end": 0.5}}).status_code == 422
    assert api.post(f"/api/sentences/{api.ids[0]}/approve", json={"result": "match", "timing": t}).status_code == 200
    d = api.get(f"/api/sentences/{api.ids[0]}/review").json()
    assert (d["status"], d["decided_by"], d["start"], d["timing_status"], d["confidence"]) == ("match", "user", 1, "verified", 0.6)
    q = api.get(f"/api/books/{api.book}/review").json()
    assert q["queues"]["timing"] == [] and q["queues"]["approved"] == [api.ids[0]] and q["flagged"] == {"timing": 1}
    api.post(f"/api/sentences/{api.ids[0]}/reopen")
    d = api.get(f"/api/sentences/{api.ids[0]}/review").json()
    assert (d["start"], d["timing_status"], d["decided_by"]) == (0, "review", "auto")
