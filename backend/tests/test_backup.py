import sqlite3

import pytest

from app import backup, config, db, migrations


def fill(word="alpha"):
    db.init()
    with db.tx() as c:
        c.execute("DELETE FROM books")
        b = c.execute("INSERT INTO books(user_id,title) VALUES (1,?)", [word]).lastrowid
        ch = c.execute("INSERT INTO chapters(book_id,position,title) VALUES (?,0,'c')", [b]).lastrowid
        s = c.execute("INSERT INTO sentences(book_id,chapter_id,position,text,original_text,word_count) VALUES (?,?,0,?,?,1)", [b, ch, word, word]).lastrowid
        c.execute("INSERT INTO sentence_progress(user_id,sentence_id,status) VALUES (1,?,'completed')", [s])
        c.execute("INSERT INTO audio_files(book_id,filename,path,sha256,seq) VALUES (?,'a','/here/a.m4b','h',1)", [b])
    return s


def test_restore_brings_everything_back_with_open_connections_and_a_safety_copy(tmp_path):
    fill("before")
    p = backup.create(dest=tmp_path / "b.db")
    reader = db.connect()
    fill("after")
    assert reader.execute("SELECT text FROM sentences").fetchone()[0] == "after"
    r = backup.restore(p)
    assert r["completed"] == 1 and reader.execute("SELECT text FROM sentences").fetchone()[0] == "before"
    s = sqlite3.connect(backup.DIR / r["safety_copy"])
    assert s.execute("SELECT text FROM sentences").fetchone()[0] == "after"
    reader.close()


def test_bad_files_are_refused_and_change_nothing(tmp_path):
    fill("keep")
    (tmp_path / "text.db").write_text("hello, not a database at all")
    sqlite3.connect(tmp_path / "other.db").execute("CREATE TABLE x(a)")
    good = backup.create(dest=tmp_path / "cut.db")
    data = good.read_bytes()
    good.write_bytes(data[:len(data) // 2])
    new = backup.create(dest=tmp_path / "new.db")
    c = sqlite3.connect(new); c.execute(f"PRAGMA user_version={migrations.LATEST + 1}"); c.close()
    for n in ("text", "other", "cut", "new"):
        with pytest.raises(backup.BadBackup):
            backup.restore(tmp_path / f"{n}.db")
    with db.tx() as c:
        assert c.execute("SELECT text FROM sentences").fetchone()[0] == "keep"


def test_old_database_is_copied_then_upgraded(tmp_path):
    fill("old")
    p = backup.create(dest=tmp_path / "old.db")
    c = sqlite3.connect(p); c.execute("DROP TABLE narration"); c.execute("ALTER TABLE sentence_audio DROP COLUMN auto_json"); c.execute("PRAGMA user_version=0"); c.commit(); c.close()
    n = len(list(backup.DIR.glob("*before-update*")))
    backup.restore(p)
    with db.tx() as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == migrations.LATEST
        assert c.execute("SELECT COUNT(*) FROM narration").fetchone()[0] == 0 and c.execute("SELECT text FROM sentences").fetchone()[0] == "old"
        assert c.execute("PRAGMA foreign_key_check").fetchone() is None
    assert len(list(backup.DIR.glob("*before-update*"))) == n + 1


def test_daily_copies_are_limited(tmp_path):
    fill()
    backup.DIR.mkdir(exist_ok=True)
    for i in range(1, 12):
        (backup.DIR / f"earshot-202501{i:02d}-000000-0-auto.db").write_bytes(b"x")
    backup.daily()
    backup.daily()
    assert len(list(backup.DIR.glob("*-auto.db"))) == 7
