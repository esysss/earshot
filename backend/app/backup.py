"""Backup, verification and restore of the single database file.

Restoring copies pages into the live database through SQLite's backup API, so no file is swapped while it is
open (this matters on Windows). A safety copy of the current state is always made first.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

from . import config, migrations

DIR = config.DATA_DIR / "backups"
TABLES = {"books", "sentences", "sentence_audio", "audio_files", "chapters", "attempts", "sentence_progress", "vocabulary", "preferences"}


class BadBackup(ValueError):
    pass


def create(tag="manual", dest: Path | None = None) -> Path:
    DIR.mkdir(parents=True, exist_ok=True)
    p = Path(dest) if dest else DIR / f"earshot-{datetime.now():%Y%m%d-%H%M%S-%f}-{tag}.db"
    if p.exists():
        raise BadBackup(f"{p} already exists")
    c = sqlite3.connect(config.DB_PATH, timeout=30)
    try:
        c.execute("VACUUM INTO ?", [str(p)])
    finally:
        c.close()
    return p


def inspect(path: Path) -> dict:
    """Open read-only, run SQLite's own checks and count what matters. Raises BadBackup if unusable."""
    try:
        c = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True, timeout=30)
        try:
            have = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if TABLES - have:
                raise BadBackup("This file is not an Earshot backup")
            v = c.execute("PRAGMA user_version").fetchone()[0]
            if v > migrations.LATEST:
                raise BadBackup("This backup comes from a newer version of Earshot. Update Earshot first")
            ok = c.execute("PRAGMA integrity_check").fetchone()[0]
            if ok != "ok":
                raise BadBackup(f"The backup is damaged: {ok}")
            if c.execute("PRAGMA foreign_key_check").fetchone():
                raise BadBackup("The backup has broken links between its tables")
            n = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("books", "sentences", "attempts", "vocabulary")}
            n["completed"] = c.execute("SELECT COUNT(*) FROM sentence_progress WHERE status='completed'").fetchone()[0]
            return {"schema": v, **n}
        finally:
            c.close()
    except sqlite3.DatabaseError as e:
        raise BadBackup(f"This file cannot be read as a database: {e}") from e


def restore(path: Path) -> dict:
    from . import db

    info = inspect(path)
    paths: dict = {}
    safety = None
    if config.DB_PATH.exists():
        c = db.connect()
        try:
            if c.execute("SELECT 1 FROM sqlite_master WHERE name='jobs'").fetchone():
                if c.execute("SELECT 1 FROM jobs WHERE status='running'").fetchone():
                    raise BadBackup("Wait for the import to finish before restoring")
                for t in ("audio_files", "documents"):
                    for r in c.execute(f"SELECT sha256,path FROM {t}"):
                        paths[r["sha256"]] = r["path"]
                safety = create("before-restore")
        finally:
            c.close()
    src, dst = sqlite3.connect(path), sqlite3.connect(config.DB_PATH, timeout=30)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
    db.init()
    with db.tx() as c:      # keep this computer's file locations; the backup may come from another one
        for t in ("audio_files", "documents"):
            for r in c.execute(f"SELECT id,sha256,path FROM {t}").fetchall():
                if not Path(r["path"]).exists() and r["sha256"] in paths:
                    c.execute(f"UPDATE {t} SET path=? WHERE id=?", [paths[r["sha256"]], r["id"]])
        c.execute("UPDATE jobs SET status='failed',error='Interrupted before the backup was made' WHERE status IN ('queued','running')")
    return {**info, "safety_copy": safety.name if safety else None}


def daily(keep=7) -> None:
    """One automatic copy per day of use; the newest `keep` are kept."""
    if not config.DB_PATH.exists():
        return
    old = sorted(DIR.glob("earshot-*-auto.db"))
    if not any(p.name.startswith(f"earshot-{datetime.now():%Y%m%d}") for p in old):
        create("auto")
        old = sorted(DIR.glob("earshot-*-auto.db"))
    for p in old[:-keep]:
        p.unlink(missing_ok=True)
