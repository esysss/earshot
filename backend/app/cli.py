"""Import a book from local files without copying them:
  python -m app.cli import --title "My Book" book.pdf part-01.m4b part-02.m4b ...
Find source files again after moving them:
  python -m app.cli relink /folder
Backups (stop the import first; the app itself may keep running):
  python -m app.cli backup [file.db]
  python -m app.cli check [file.db]
  python -m app.cli restore file.db
Classify the narration of every book again:
  python -m app.cli narration
"""
import argparse
from pathlib import Path

from . import backup, config, db
from .main import USER, register
from .pipeline import audio, mend, narration

SUFFIXES = {".pdf", ".m4b", ".m4a", ".mp3", ".aac", ".flac", ".ogg", ".opus", ".wav"}


def relink(folder: Path):
    missing = 0
    found = {audio.sha256(p): p.resolve() for p in sorted(folder.rglob("*")) if p.is_file() and p.suffix.lower() in SUFFIXES}
    with db.tx() as c:
        for t in ("audio_files", "documents"):
            for x in c.execute(f"SELECT id,filename,sha256 FROM {t}").fetchall():
                if p := found.get(x["sha256"]):
                    c.execute(f"UPDATE {t} SET path=? WHERE id=?", [str(p), x["id"]])
                missing += not p
                print("found  " if p else "MISSING", x["filename"])
    if missing:
        raise SystemExit(f"{missing} files were not found in {folder}")


def main():
    ap = argparse.ArgumentParser(prog="app.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("import")
    i.add_argument("--title", required=True)
    i.add_argument("--author", default="")
    i.add_argument("files", nargs="+", type=Path)
    r = sub.add_parser("relink", help="find moved source files again by their contents")
    r.add_argument("folder", type=Path)
    for name, need in (("backup", "?"), ("check", "?"), ("restore", None)):
        p = sub.add_parser(name)
        p.add_argument("file", type=Path, **({"nargs": need} if need else {}))
    sub.add_parser("narration")
    a = ap.parse_args()
    try:
        if a.cmd == "check":
            return print("OK", backup.inspect(a.file or config.DB_PATH))
        if a.cmd == "restore":
            return print("Restored", backup.restore(a.file))
        db.init()
        if a.cmd == "backup":
            p = backup.create(dest=a.file)
            return print("Saved", p, backup.inspect(p))
    except backup.BadBackup as e:
        raise SystemExit(f"Not done: {e}")
    if a.cmd == "relink":
        if not a.folder.is_dir():
            raise SystemExit(f"Not a folder: {a.folder}")
        return relink(a.folder)
    if a.cmd == "narration":
        c = db.connect()
        for b in c.execute("SELECT id,title FROM books").fetchall():
            with db.tx() as t:
                print(b["title"], "clip edges repaired:", len(mend.mend(t, b["id"])))
            print(b["title"], narration.analyse(c, b["id"], listen=True))
        return None
    with db.tx() as c:
        b = c.execute("INSERT INTO books(user_id,title,author) VALUES (?,?,?)", [USER, a.title, a.author]).lastrowid
        for f in a.files:
            print(f.name, register(c, b, f.resolve(), f.name))
        j = c.execute("INSERT INTO jobs(book_id,kind,stage,status,attempts) VALUES (?,'import','queued','running',1)", [b]).lastrowid
    from .pipeline import importer

    importer.run(j)
    with db.tx() as c:
        c.execute("UPDATE jobs SET status='done' WHERE id=?", [j])
    print("Imported as book", b)


if __name__ == "__main__":
    main()
