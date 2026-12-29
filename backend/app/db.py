import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from . import backup, config, migrations

DEFAULT_PREFS = {
    "mode": "spelling", "punctuation": False, "capitalization": False, "accents": False,
    "speed": 1.0, "volume": 1.0, "auto_advance": True, "advance_delay": 1.5, "auto_play": True,
    "max_attempts": 0, "replay_after_mistake": True, "loop": False, "theme": "system",
    "daily_target": 20, "typing_size": "large",
    "shortcuts": {"replay": "alt+r", "playpause": "alt+p", "phrase": "alt+h", "slower": "alt+,", "faster": "alt+.",
                  "loop": "alt+l", "clear": "alt+c", "skip": "alt+s", "previous": "alt+b", "next": "alt+n"},
}


def connect() -> sqlite3.Connection:
    c = sqlite3.connect(config.DB_PATH, timeout=30, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA synchronous=FULL")
    return c


@contextmanager
def tx():
    """One transaction: commits on success, rolls back on any error."""
    c = connect()
    try:
        with c:
            yield c
    finally:
        c.close()


def init():
    c = connect()
    c.execute("PRAGMA journal_mode=WAL")
    old = c.execute("SELECT 1 FROM sqlite_master WHERE name='books'").fetchone()
    if old and c.execute("PRAGMA user_version").fetchone()[0] < migrations.LATEST:
        backup.create("before-update")
    c.executescript((Path(__file__).parent / "schema.sql").read_text(encoding="utf-8"))
    migrations.apply(c)
    with c:
        c.execute("INSERT OR IGNORE INTO users(id,name) VALUES (1,'Me')")
        c.execute("INSERT OR IGNORE INTO preferences(user_id,json) VALUES (1,?)", [json.dumps(DEFAULT_PREFS)])
    c.close()


def prefs(c, user=1) -> dict:
    r = c.execute("SELECT json FROM preferences WHERE user_id=?", [user]).fetchone()
    return {**DEFAULT_PREFS, **(json.loads(r["json"]) if r else {})}


def rows(cur) -> list[dict]:
    return [dict(r) for r in cur.fetchall()]
