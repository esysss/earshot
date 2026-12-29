"""HTTP API. Sentence text is only sent to the practice screen after an answer has been submitted."""
from __future__ import annotations

import hmac
import json
import mimetypes
import random
import re
import shutil
import sqlite3
import tempfile
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from . import backup as bk
from . import clips, config, db, jobs
from .dictionary import lookup
from .learning.srs import quality, sm2
from .learning.validate import Rules, check, tokenize
from .learning.wording import separate
from .pipeline import audio, importer, narration
from .textnorm import norm_words

# Windows can map .js to text/plain in its registry, which stops browsers from running the page.
for _t, _e in (("text/javascript", ".js"), ("text/css", ".css"), ("font/woff2", ".woff2"), ("image/svg+xml", ".svg")):
    mimetypes.add_type(_t, _e)

USER = 1
PLAYABLE = "sa.status IN ('aligned','review','verified')"
VOCAB_TYPES = {"misspelled", "contraction", "homophone", "form", "accent", "spacing"}


@asynccontextmanager
async def lifespan(_):
    db.init()
    bk.daily()
    jobs.start()
    yield


def auth(request: Request):
    if config.ACCESS_TOKEN and not hmac.compare_digest(request.headers.get("x-earshot-token", ""), config.ACCESS_TOKEN):
        raise HTTPException(401, "Access code required")


app = FastAPI(title="Earshot", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
api = Depends(auth)


@app.middleware("http")
async def private(request, call_next):
    r = await call_next(request)
    if request.url.path.startswith("/api"):
        r.headers["Cache-Control"] = "private, no-store"
        r.headers["X-Robots-Tag"] = "noindex"
    return r


def conn():
    c = db.connect()
    try:
        with c:
            yield c
    finally:
        c.close()


C = Depends(conn)


def one(c, q, a=(), what="Item"):
    r = c.execute(q, a).fetchone()
    if not r:
        raise HTTPException(404, f"{what} not found")
    return r


# ---------------------------------------------------------------- books and import

class BookIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    author: str = ""


@app.get("/api/books", dependencies=[api])
def books(c=C):
    out = db.rows(c.execute("SELECT id,title,author,status,verified_at,created_at FROM books WHERE user_id=? ORDER BY id", [USER]))
    for b in out:
        b.update(book_totals(c, b["id"]))
        b["job"] = job(c, b["id"])
    return out


def job(c, book):
    r = c.execute("SELECT id,status,stage,progress,message,error,attempts FROM jobs WHERE book_id=? ORDER BY id DESC LIMIT 1", [book]).fetchone()
    return dict(r) if r else None


def book_totals(c, book):
    r = c.execute(f"""SELECT COUNT(*) total, COALESCE(SUM(p.status='completed'),0) completed
        FROM sentences s JOIN chapters ch ON ch.id=s.chapter_id AND ch.included=1
        JOIN sentence_audio sa ON sa.sentence_id=s.id AND {PLAYABLE}
        LEFT JOIN sentence_progress p ON p.sentence_id=s.id AND p.user_id=? WHERE s.book_id=? AND s.kind='body'""", [USER, book]).fetchone()
    return dict(r)


@app.post("/api/books", dependencies=[api], status_code=201)
def add_book(b: BookIn, c=C):
    return {"id": c.execute("INSERT INTO books(user_id,title,author) VALUES (?,?,?)", [USER, b.title.strip(), b.author.strip()]).lastrowid}


@app.patch("/api/books/{book}", dependencies=[api])
def edit_book(book: int, b: BookIn, c=C):
    c.execute("UPDATE books SET title=?,author=? WHERE id=?", [b.title.strip(), b.author.strip(), book])
    return {"ok": True}


@app.delete("/api/books/{book}", dependencies=[api])
def delete_book(book: int, c=C):
    if c.execute("SELECT 1 FROM jobs WHERE book_id=? AND status='running'", [book]).fetchone():
        raise HTTPException(409, "Wait for the import to finish before deleting this book")
    c.execute("DELETE FROM books WHERE id=?", [book])
    shutil.rmtree(config.MEDIA_DIR / str(book), ignore_errors=True)
    return {"ok": True}


@app.post("/api/books/{book}/upload", dependencies=[api])
async def upload(book: int, request: Request, filename: str, offset: int, total: int):
    """Resumable chunked upload (chunks stay below common proxy limits)."""
    name = Path(filename.replace("\\", "/")).name
    ext = Path(name).suffix.lower()
    if ext not in (".pdf", ".m4b", ".m4a", ".mp3", ".aac", ".flac", ".ogg", ".opus", ".wav"):
        raise HTTPException(415, f"{name}: only PDF and audiobook files can be imported")
    folder = config.MEDIA_DIR / str(book)
    folder.mkdir(parents=True, exist_ok=True)
    part = folder / (name + ".part")
    have = part.stat().st_size if part.exists() else 0
    if offset == 0:
        have = 0
    elif offset != have:
        return {"received": have, "done": False}
    data = await request.body()
    with open(part, "ab" if offset else "wb") as f:
        f.write(data)
    have += len(data)
    if have < total:
        return {"received": have, "done": False}
    dest = folder / name
    part.replace(dest)
    with db.tx() as c:
        one(c, "SELECT id FROM books WHERE id=?", [book], "Book")
        return {"received": have, "done": True, **register(c, book, dest, name)}


def register(c, book, path: Path, name: str):
    digest = audio.sha256(path)
    if path.suffix.lower() == ".pdf":
        with open(path, "rb") as f:
            if f.read(5) != b"%PDF-":
                raise HTTPException(415, f"{name} is not a PDF")
        if c.execute("SELECT 1 FROM chapters WHERE book_id=?", [book]).fetchone():
            raise HTTPException(409, "This book already has its text. Add a new book to import a different PDF")
        c.execute("DELETE FROM documents WHERE book_id=?", [book])
        c.execute("INSERT INTO documents(book_id,filename,path,sha256,size) VALUES (?,?,?,?,?)", [book, name, str(path), digest, path.stat().st_size])
        return {"kind": "pdf"}
    dup = c.execute("SELECT filename FROM audio_files WHERE book_id=? AND sha256=?", [book, digest]).fetchone()
    if dup:
        return {"kind": "audio", "duplicate_of": dup["filename"]}
    n = audio.sequence_from_name(name)
    c.execute("INSERT INTO audio_files(book_id,filename,path,sha256,size,seq,name_seq) VALUES (?,?,?,?,?,?,?)",
              [book, name, str(path), digest, path.stat().st_size, n if n is not None else 9999, n])
    return {"kind": "audio"}


@app.post("/api/books/{book}/process", dependencies=[api])
def process(book: int):
    with db.tx() as c:
        one(c, "SELECT id FROM books WHERE id=?", [book], "Book")
        if not c.execute("SELECT 1 FROM documents WHERE book_id=?", [book]).fetchone():
            raise HTTPException(422, "Add the PDF first")
        if not c.execute("SELECT 1 FROM audio_files WHERE book_id=?", [book]).fetchone():
            raise HTTPException(422, "Add the audiobook files first")
        c.execute("UPDATE audio_files SET status='uploaded',codec=NULL,error=NULL WHERE book_id=? AND status='failed'", [book])
    return {"job_id": jobs.enqueue(book)}


@app.get("/api/books/{book}/import", dependencies=[api])
def import_report(book: int, c=C):
    b = dict(one(c, "SELECT * FROM books WHERE id=?", [book], "Book"))
    doc = c.execute("SELECT filename,size,pages,report_json FROM documents WHERE book_id=?", [book]).fetchone()
    fs = db.rows(c.execute("SELECT * FROM audio_files WHERE book_id=? ORDER BY seq,id", [book]))
    chapters = db.rows(c.execute("""SELECT ch.*, COUNT(s.id) sentences, SUM(sa.status='aligned') aligned, SUM(sa.status='verified') verified,
        SUM(sa.status='review') review, SUM(sa.status='unmatched') unmatched, AVG(sa.confidence) confidence
        FROM chapters ch LEFT JOIN sentences s ON s.chapter_id=ch.id AND s.kind='body' LEFT JOIN sentence_audio sa ON sa.sentence_id=s.id
        WHERE ch.book_id=? GROUP BY ch.id ORDER BY ch.position""", [book]))
    spans = db.rows(c.execute("""SELECT ca.* FROM chapter_audio ca JOIN chapters ch ON ch.id=ca.chapter_id WHERE ch.book_id=?
        ORDER BY ch.position,ca.position""", [book]))
    title = {ch["id"]: ch["title"] for ch in chapters}
    for ch in chapters:
        ch["audio"] = [s for s in spans if s["chapter_id"] == ch["id"]]
    for f in fs:
        f.pop("path")
        f["tags"] = json.loads(f.pop("tags_json") or "{}")
        f["markers"] = db.rows(c.execute('SELECT title,start,"end" FROM audio_markers WHERE audio_file_id=? ORDER BY start', [f["id"]]))
        f["chapters"] = [{"id": s["chapter_id"], "title": title[s["chapter_id"]], "start": s["start"], "end": s["end"]}
                         for s in spans if s["audio_file_id"] == f["id"]]
    cov = json.loads(b.pop("coverage_json") or "null")
    d = dict(doc) if doc else None
    if d:
        d["report"] = json.loads(d.pop("report_json") or "null")
    checks = import_checks(fs, chapters, cov)
    q = review_queue(book, c)
    if cov:
        left = q["status"]["review"]
        checks.append({"ok": left == 0, "label": "Every sentence is matched or approved", "detail": f"{left} still need your ear" if left else ""})
    return {"book": b, "document": d, "files": fs, "chapters": chapters, "coverage": cov, "checks": checks, "wording": q["status"], "job": job(c, book)}


def import_checks(fs, chapters, cov):
    out = []

    def add(ok, label, detail=""):
        out.append({"ok": ok, "label": label, "detail": detail})
    if not fs:
        return out
    bad = [f["filename"] for f in fs if f["status"] == "failed" or f["error"]]
    add(not bad, "All files can be read", ", ".join(bad))
    names = [f["name_seq"] for f in fs]
    total = next((f["tag_total"] for f in fs if f["tag_total"]), None)
    if None not in names:
        want = max(max(names), total or 0)
        miss = sorted(set(range(1, want + 1)) - set(names))
        dup = sorted({n for n in names if names.count(n) > 1})
        add(not miss and not dup, "No file is missing or repeated",
            "; ".join(filter(None, [f"Missing: {', '.join(map(str, miss))}" if miss else "", f"Repeated: {', '.join(map(str, dup))}" if dup else ""])) or f"{len(fs)} of {want}")
    tags = [f["tag_seq"] for f in fs]
    if any(tags):
        add(all(t is not None for t in tags) and tags == sorted(tags), "Playback order agrees with the track tags")
    if cov:
        known = [f["content_pos"] for f in fs if f["content_pos"] is not None]
        silent = [f["filename"] for f in fs if f["content_pos"] is None]
        add(known == sorted(known) and not silent, "Playback order agrees with what is spoken",
            f"No clear match with the PDF: {', '.join(silent)}" if silent else "")
        inc = [ch for ch in chapters if ch["included"]]
        firsts = [(next(i for i, f in enumerate(fs) if f["id"] == ch["audio"][0]["audio_file_id"]), ch["audio"][0]["start"]) for ch in inc if ch["audio"]]
        add(firsts == sorted(firsts) and all(ch["audio"] for ch in inc) and bool(inc), "Chapters follow each other in the narration",
            "" if inc else "No chapter matches the audio well enough to practise")
        d = [g for g in cov["audio_only"] if g["kind"] == "duplicate"]
        add(not d, "No narration is repeated", f"{len(d)} passages to check" if d else "")
        p = [g for g in cov["pdf_only"] if g["included"]]
        add(not p, "Every passage of the chapters is narrated", f"{len(p)} passage{'s have' if len(p) > 1 else ' has'} no matching narration" if p else "")
        if not any(ch["sentences"] for ch in inc):
            add(False, "There are sentences to practise", "No sentences are in practice yet")
    return out


class Order(BaseModel):
    ids: list[int] | None = None
    by: Literal["name", "content"] | None = None


@app.put("/api/books/{book}/order", dependencies=[api])
def set_order(book: int, o: Order, c=C):
    fs = c.execute("SELECT * FROM audio_files WHERE book_id=? ORDER BY seq,id", [book]).fetchall()
    if o.ids is not None:
        if sorted(o.ids) != sorted(f["id"] for f in fs):
            raise HTTPException(422, "The order must list every file once")
        ids = o.ids
    elif o.by == "content":
        ids = [f["id"] for f in sorted(fs, key=lambda f: (f["content_pos"] is None, f["content_pos"] or 0, f["seq"]))]
    else:
        ids = [f["id"] for f in sorted(fs, key=lambda f: (f["name_seq"] is None, f["name_seq"] or 0, f["filename"]))]
    for i, x in enumerate(ids):
        c.execute("UPDATE audio_files SET seq=? WHERE id=?", [i + 1, x])
    return {"ok": True}


@app.delete("/api/audio/{fid}", dependencies=[api])
def remove_audio(fid: int, c=C):
    f = one(c, "SELECT * FROM audio_files WHERE id=?", [fid], "File")
    c.execute("DELETE FROM audio_files WHERE id=?", [fid])
    if Path(f["path"]).is_relative_to(config.MEDIA_DIR):
        Path(f["path"]).unlink(missing_ok=True)
    return {"ok": True}


@app.post("/api/books/{book}/verify", dependencies=[api])
def verify_import(book: int, c=C):
    r = import_report(book, c)
    if r["job"] and r["job"]["status"] in ("queued", "running"):
        raise HTTPException(409, "The import is still running")
    left = [f["filename"] for f in r["files"] if f["status"] != "transcribed"]
    if left or not r["coverage"]:
        raise HTTPException(422, "Not every file has been processed: " + ", ".join(left))
    c.execute("UPDATE books SET status='ready',verified_at=datetime('now') WHERE id=?", [book])
    return {"ok": True}


class ChapterIn(BaseModel):
    title: str | None = None
    included: bool | None = None
    first_sentence_id: int | None = None   # move the boundary with the previous chapter


@app.patch("/api/chapters/{cid}", dependencies=[api])
def edit_chapter(cid: int, x: ChapterIn, c=C):
    ch = one(c, "SELECT * FROM chapters WHERE id=?", [cid], "Chapter")
    if x.title:
        c.execute("UPDATE chapters SET title=? WHERE id=?", [x.title.strip(), cid])
    if x.included is not None:
        c.execute("UPDATE chapters SET included=? WHERE id=?", [int(x.included), cid])
    if x.first_sentence_id:
        s = one(c, "SELECT * FROM sentences WHERE id=? AND book_id=?", [x.first_sentence_id, ch["book_id"]], "Sentence")
        prev = one(c, "SELECT id FROM chapters WHERE book_id=? AND position<? ORDER BY position DESC LIMIT 1", [ch["book_id"], ch["position"]], "Previous chapter")
        if s["chapter_id"] not in (cid, prev["id"]):
            raise HTTPException(422, "Choose a sentence from this chapter or the one before it")
        c.execute("UPDATE sentences SET chapter_id=? WHERE chapter_id IN (?,?) AND position<?", [prev["id"], cid, prev["id"], s["position"]])
        c.execute("UPDATE sentences SET chapter_id=? WHERE chapter_id IN (?,?) AND position>=?", [cid, cid, prev["id"], s["position"]])
        importer.rebuild_chapter_audio(c, ch["book_id"])
    return {"ok": True}


class Region(BaseModel):
    from_file: int
    from_time: float = Field(ge=0)
    to_file: int
    to_time: float = Field(ge=0)


@app.post("/api/chapters/{cid}/realign", dependencies=[api])
def realign(cid: int, x: Region):
    c = db.connect()
    try:
        return {"match_rate": importer.realign_chapter(c, cid, x.from_file, x.from_time, x.to_file, x.to_time)}
    except ValueError as e:
        raise HTTPException(422, str(e))
    finally:
        c.close()


@app.get("/api/chapters/{cid}/sentences", dependencies=[api])
def chapter_sentences(cid: int, filter: str = "all", offset: int = 0, limit: int = 100, at: int | None = None, c=C):
    w = {"all": "", "flagged": "AND sa.status IN ('review','unmatched')", "edited": "AND s.edited=1"}.get(filter, "")
    q = f"""FROM sentences s LEFT JOIN sentence_audio sa ON sa.sentence_id=s.id LEFT JOIN audio_files f ON f.id=sa.audio_file_id
            WHERE s.chapter_id=? {w}"""
    n = c.execute("SELECT COUNT(*) n " + q, [cid]).fetchone()["n"]
    if at:   # open the page that contains this sentence
        k = c.execute("SELECT COUNT(*) n " + q + " AND s.position<(SELECT position FROM sentences WHERE id=?)", [cid, at]).fetchone()["n"]
        offset = k - k % min(limit, 200)
    return {"total": n, "offset": offset, "items": db.rows(c.execute(f"""SELECT s.id,s.position,s.kind,s.paragraph,s.page,s.text,s.original_text,s.edited,
        sa.audio_file_id,sa.start,sa.end_file_id,sa."end",sa.confidence,sa.status,f.seq file_seq {q} ORDER BY s.position LIMIT ? OFFSET ?""",
        [cid, min(limit, 200), offset]))}


class SentenceIn(BaseModel):
    text: str | None = Field(None, min_length=1, max_length=5000)
    kind: Literal["body", "heading", "excluded"] | None = None


@app.patch("/api/sentences/{sid}", dependencies=[api])
def edit_sentence(sid: int, x: SentenceIn, c=C):
    s = one(c, "SELECT * FROM sentences WHERE id=?", [sid], "Sentence")
    if x.text is not None:
        t = re.sub(r"\s+", " ", x.text).strip()
        c.execute("UPDATE sentences SET text=?,word_count=?,edited=? WHERE id=?", [t, len(t.split()), int(t != s["original_text"]), sid])
    if x.kind:
        c.execute("UPDATE sentences SET kind=? WHERE id=?", [x.kind, sid])
    refresh(c, sid)
    return {"ok": True}


class Timing(BaseModel):
    file_id: int
    start: float = Field(ge=0)
    end: float
    end_file_id: int | None = None


@app.put("/api/sentences/{sid}/timing", dependencies=[api])
def set_timing(sid: int, x: Timing, c=C):
    save_timing(c, sid, x)
    refresh(c, sid)
    return {"ok": True}


def refresh(c, sid):
    """Compare one sentence with the narration again after its text or timing changed."""
    c.execute("UPDATE narration SET decided_by='auto' WHERE sentence_id=?", [sid])
    c.commit()
    narration.analyse(c, one(c, "SELECT book_id FROM sentences WHERE id=?", [sid])["book_id"], sid)


def save_timing(c, sid, x: Timing):
    s = one(c, "SELECT * FROM sentences WHERE id=?", [sid], "Sentence")
    f = one(c, "SELECT * FROM audio_files WHERE id=? AND book_id=?", [x.file_id, s["book_id"]], "File")
    g = one(c, "SELECT * FROM audio_files WHERE id=? AND book_id=?", [x.end_file_id or x.file_id, s["book_id"]], "File")
    if f["id"] == g["id"] and not 0.1 <= x.end - x.start <= 180:
        raise HTTPException(422, "A sentence must last between 0.1 and 180 seconds")
    if x.start > f["duration"] or x.end > g["duration"] + 0.5:
        raise HTTPException(422, "The time lies outside the file")
    if f["seq"] > g["seq"] or (f["id"] == g["id"] and x.end <= x.start):
        raise HTTPException(422, "The end must come after the start")
    a = c.execute("SELECT * FROM sentence_audio WHERE sentence_id=?", [sid]).fetchone()
    # The measured confidence stays visible: approving a sentence is a decision, not a better measurement.
    auto = a["auto_json"] or json.dumps({k: a[k] for k in ("audio_file_id", "start", "end_file_id", "end", "status")}) if a else None
    c.execute("""INSERT INTO sentence_audio(sentence_id,audio_file_id,start,end_file_id,"end",confidence,status,words_json,auto_json) VALUES (?,?,?,?,?,0,'verified','[]',?)
        ON CONFLICT(sentence_id) DO UPDATE SET audio_file_id=excluded.audio_file_id,start=excluded.start,end_file_id=excluded.end_file_id,
        "end"=excluded."end",status='verified',auto_json=excluded.auto_json""", [sid, f["id"], x.start, g["id"], min(x.end, g["duration"]), auto])


# ---------------------------------------------------------------- review of uncertain sentences and wording

QUEUES = {"timing": "n.queue='timing' AND n.status='review'", "wording": "n.queue='wording' AND n.status='review'",
          "no_audio": "n.queue='no_audio' AND n.status='review'", "differs": "n.status='differs'",
          "approved": "n.decided_by='user'"}


@app.get("/api/books/{book}/review", dependencies=[api])
def review_queue(book: int, c=C):
    """Identifiers per queue, in book order. `flagged` counts everything ever flagged, including what is approved."""
    base = "FROM narration n JOIN sentences s ON s.id=n.sentence_id AND s.kind='body' JOIN chapters ch ON ch.id=s.chapter_id AND ch.included=1 WHERE s.book_id=?"
    out = {k: [r["id"] for r in c.execute(f"SELECT s.id {base} AND {w} ORDER BY s.position", [book])] for k, w in QUEUES.items()}
    st = {r["status"]: r["n"] for r in c.execute(f"SELECT n.status,COUNT(*) n {base} GROUP BY n.status", [book])}
    fl = {r["queue"]: r["n"] for r in c.execute(f"SELECT n.queue,COUNT(*) n {base} AND n.queue IS NOT NULL GROUP BY n.queue", [book])}
    return {"queues": out, "status": {k: st.get(k, 0) for k in ("match", "differs", "review")}, "flagged": fl}


@app.get("/api/sentences/{sid}/review", dependencies=[api])
def review_item(sid: int, c=C):
    s = dict(one(c, """SELECT s.id,s.book_id,s.chapter_id,s.position,s.page,s.kind,s.text,s.original_text,s.edited,ch.title chapter,a.audio_file_id,a.start,
        a.end_file_id,a."end",a.confidence,a.status timing_status,a.auto_json,n.status,n.transcript,n.second_transcript,n.diffs_json,n.reasons_json,n.queue,n.decided_by,n.decided_at
        FROM sentences s JOIN chapters ch ON ch.id=s.chapter_id LEFT JOIN sentence_audio a ON a.sentence_id=s.id
        LEFT JOIN narration n ON n.sentence_id=s.id WHERE s.id=?""", [sid], "Sentence"))
    s["diffs"], s["reasons"] = json.loads(s.pop("diffs_json") or "[]"), json.loads(s.pop("reasons_json") or "[]")
    s["moved"] = bool(s.pop("auto_json"))
    near = lambda op, o: c.execute(f"""SELECT s.text,a.audio_file_id,a.start,a.end_file_id,a."end" FROM sentences s LEFT JOIN sentence_audio a ON a.sentence_id=s.id
        WHERE s.book_id=? AND s.position{op}? AND s.kind!='excluded' ORDER BY s.position {o} LIMIT 1""", [s["book_id"], s["position"]]).fetchone()
    s["before"], s["after"] = (dict(r) if r else None for r in (near("<", "DESC"), near(">", "ASC")))
    s["printed_words"] = norm_words(s["text"])
    s["files"] = db.rows(c.execute("SELECT id,seq,filename,duration FROM audio_files WHERE book_id=? ORDER BY seq,id", [s["book_id"]]))
    return s


class Approval(BaseModel):
    result: Literal["match", "differs"]
    transcript: str | None = Field(None, max_length=5000)   # what the narrator says, when it differs
    timing: Timing


@app.post("/api/sentences/{sid}/approve", dependencies=[api])
def approve(sid: int, x: Approval, c=C):
    """Only ever called by a person pressing Approve; nothing in the import writes decided_by='user'."""
    s = one(c, "SELECT * FROM sentences WHERE id=?", [sid], "Sentence")
    heard, diffs = s["text"], []
    if x.result == "differs":
        heard = re.sub(r"\s+", " ", x.transcript or "").strip()
        diffs = narration.spelled([{**d, "sure": True} for d in narration.compare(norm_words(s["text"]), norm_words(heard))], s["text"], heard)
        if not heard or not diffs:
            raise HTTPException(422, "Write what the narrator says. It currently has the same words as the page")
    save_timing(c, sid, x.timing)
    c.execute("""INSERT INTO narration(sentence_id,status,transcript,diffs_json,decided_by,decided_at) VALUES (?,?,?,?,'user',datetime('now'))
        ON CONFLICT(sentence_id) DO UPDATE SET status=excluded.status,transcript=excluded.transcript,diffs_json=excluded.diffs_json,
        decided_by='user',decided_at=excluded.decided_at""", [sid, x.result, heard, json.dumps(diffs, ensure_ascii=False)])
    return {"ok": True}


@app.post("/api/sentences/{sid}/reopen", dependencies=[api])
def reopen(sid: int, c=C):
    """Undo an approval: the automatic timing and the original flag come back."""
    a = one(c, "SELECT auto_json FROM sentence_audio WHERE sentence_id=?", [sid], "Timing")
    if a["auto_json"]:
        o = json.loads(a["auto_json"])
        c.execute("""UPDATE sentence_audio SET audio_file_id=?,start=?,end_file_id=?,"end"=?,status=?,auto_json=NULL WHERE sentence_id=?""",
                  [o["audio_file_id"], o["start"], o["end_file_id"], o["end"], o["status"], sid])
    refresh(c, sid)
    return {"ok": True}


# ---------------------------------------------------------------- audio

def segments(c, sid, pad=0.0):
    a = one(c, "SELECT * FROM sentence_audio WHERE sentence_id=? AND audio_file_id IS NOT NULL", [sid], "Audio for this sentence")
    if a["status"] == "review" and pad == 0:
        pad = 1.5   # uncertain match: play a wider piece
    return span(c, a["audio_file_id"], a["start"] - pad, a["end_file_id"], a["end"] + pad), a


def span(c, f0, t0, f1, t1):
    a, b = one(c, "SELECT * FROM audio_files WHERE id=?", [f0], "File"), one(c, "SELECT * FROM audio_files WHERE id=?", [f1], "File")
    if f0 == f1:
        return [(a, max(0, t0), min(t1, a["duration"]))]
    mid = c.execute("SELECT * FROM audio_files WHERE book_id=? AND seq>? AND seq<? ORDER BY seq", [a["book_id"], a["seq"], b["seq"]]).fetchall()
    return [(a, max(0, t0), a["duration"]), *[(m, 0, m["duration"]) for m in mid], (b, 0, min(t1, b["duration"]))]


def send_clip(segs):
    if sum(e - s for _, s, e in segs) > 300:
        raise HTTPException(422, "Choose at most five minutes")
    try:
        return FileResponse(clips.clip([(f["path"], s, e) for f, s, e in segs]), media_type="audio/mpeg")
    except Exception:
        raise HTTPException(410, "The original audio file could not be read. Check that it is still in the media folder")


@app.get("/api/sentences/{sid}/clip", dependencies=[api])
def sentence_clip(sid: int, pad: float = 0, c=C):
    return send_clip(segments(c, sid, min(max(pad, 0), 20))[0])


@app.get("/api/audio/{fid}/clip", dependencies=[api])
def raw_clip(fid: int, start: float, end: float, c=C):
    return send_clip(span(c, fid, start, fid, end))


@app.get("/api/audio/{fid}/peaks", dependencies=[api])
def peaks(fid: int, start: float, end: float, c=C):
    f = one(c, "SELECT * FROM audio_files WHERE id=?", [fid], "File")
    return {"peaks": clips.peaks(f["sha256"], start, min(end, start + 300))}


def word_times(c, a):
    """Clip-relative times for each normalised word of the sentence."""
    segs, _ = segments(c, a["sentence_id"])
    base, off = {}, 0.0
    for f, s, e in segs:
        base[f["id"]] = off - s
        off += e - s
    return {i: (base[f] + s, base[f] + e, f, s, e) for i, f, s, e in json.loads(a["words_json"] or "[]") if f in base}, off, base


def phrases(c, text, a):
    """Listening chunks for long sentences, cut at punctuation and real pauses."""
    t, total, base = word_times(c, a)
    raw, k, units = text.split(), 0, []
    for r in raw:
        n = len(norm_words(r))
        units.append((k, k + n, bool(re.search(r"[,;:.!?—…)”]$", r))))
        k += n
    if k <= 9 or len(t) < k * 0.8:
        return []
    cuts, last = [], 0
    for a0, b0, stop in units:
        if b0 - last >= (4 if stop else 9) and k - b0 >= 3 and b0 in t:
            prev = t.get(b0 - 1)
            f, w = t[b0][2], t[b0][3]
            sha = c.execute("SELECT sha256 FROM audio_files WHERE id=?", [f]).fetchone()["sha256"]
            e = clips.edges(sha)
            lo = prev[3] + 0.05 if prev and prev[2] == f else w - 0.4
            cut = e.quietest(0, max(lo, w - 1.2), w + 0.06) if e else w - 0.05
            cuts.append(round(base[f] + cut, 2))
            last = b0
    pts = [0.0, *cuts, round(total, 2)]
    return [[x, y] for x, y in zip(pts, pts[1:]) if y - x > 0.2]


# ---------------------------------------------------------------- chapters and practice

@app.get("/api/books/{book}/chapters", dependencies=[api])
def chapters(book: int, c=C):
    return db.rows(c.execute(f"""SELECT ch.id,ch.position,ch.title,ch.page_start,ch.page_end,COUNT(s.id) total,
        COALESCE(SUM(p.status='completed'),0) completed, COALESCE(SUM(p.ever_wrong),0) mistakes, AVG(p.first_accuracy) accuracy,
        COALESCE(SUM(s.word_count),0) words, cp.sentence_id resume_id, cp.updated_at last_at
        FROM chapters ch JOIN sentences s ON s.chapter_id=ch.id AND s.kind='body' JOIN sentence_audio sa ON sa.sentence_id=s.id AND {PLAYABLE}
        LEFT JOIN sentence_progress p ON p.sentence_id=s.id AND p.user_id=?
        LEFT JOIN chapter_progress cp ON cp.chapter_id=ch.id AND cp.user_id=?
        WHERE ch.book_id=? AND ch.included=1 GROUP BY ch.id ORDER BY ch.position""", [USER, USER, book]))


class Start(BaseModel):
    book_id: int
    chapter_id: int | None = None
    mode: Literal["chapter", "full", "revision", "mistakes", "random", "words"] = "chapter"
    limit: int = Field(20, ge=1, le=100)
    max_words: int = Field(0, ge=0)


@app.post("/api/practice/start", dependencies=[api])
def start(x: Start, c=C):
    base = f"""FROM sentences s JOIN chapters ch ON ch.id=s.chapter_id AND ch.included=1
        JOIN sentence_audio sa ON sa.sentence_id=s.id AND {PLAYABLE}
        LEFT JOIN sentence_progress p ON p.sentence_id=s.id AND p.user_id={USER} WHERE s.kind='body' AND s.book_id=?"""
    a: list = [x.book_id]
    if x.chapter_id:
        base += " AND s.chapter_id=?"
        a.append(x.chapter_id)
    if x.max_words:
        base += " AND s.word_count<=?"
        a.append(x.max_words)
    sel = "SELECT s.id,p.status "
    index = 0
    if x.mode in ("chapter", "full"):
        if not x.chapter_id:
            raise HTTPException(422, "Choose a chapter")
        q = db.rows(c.execute(sel + base + " ORDER BY s.position", a))
        if x.mode == "chapter":
            r = c.execute("SELECT sentence_id FROM chapter_progress WHERE user_id=? AND chapter_id=?", [USER, x.chapter_id]).fetchone()
            at = next((i for i, s in enumerate(q) if r and s["id"] == r["sentence_id"]), 0)
            todo = [i for i, s in enumerate(q) if s["status"] != "completed"]
            index = next((i for i in todo if i >= at), todo[0] if todo else 0)
    elif x.mode == "revision":
        q = db.rows(c.execute(sel + base + """ AND NOT EXISTS (SELECT 1 FROM sentences s2 JOIN sentence_audio b ON b.sentence_id=s2.id AND b.status!='unmatched'
            LEFT JOIN sentence_progress p2 ON p2.sentence_id=s2.id AND p2.user_id=? WHERE s2.chapter_id=s.chapter_id AND s2.kind='body'
            AND COALESCE(p2.status,'')!='completed') ORDER BY s.position""", [*a, USER]))
    elif x.mode == "mistakes":
        q = db.rows(c.execute(sel + base + " AND p.ever_wrong=1 ORDER BY (p.status='completed'), p.first_accuracy, p.updated_at LIMIT ?", [*a, x.limit]))
    elif x.mode == "random":
        q = db.rows(c.execute(sel + base + " ORDER BY random() LIMIT ?", [*a, x.limit]))
    else:  # sentences containing difficult words, most urgent words first
        words = [r["word_key"] for r in c.execute("SELECT word_key FROM vocabulary WHERE user_id=? AND book_id=? ORDER BY due_date,mistakes DESC LIMIT 60", [USER, x.book_id])]
        pool = db.rows(c.execute("SELECT s.id,p.status,s.text " + base + " AND s.word_count<=25", a))
        random.shuffle(pool)
        ix: dict = {}
        for s in pool:
            for k in {t.raw.lower() for t in tokenize(s["text"])}:
                ix.setdefault(k, []).append(s)
        seen, q = set(), []
        for rnd in range(3):
            for w in words:
                s = next((s for s in ix.get(w, []) if s["id"] not in seen), None)
                if s and len(q) < x.limit:
                    seen.add(s["id"])
                    q.append({"id": s["id"], "status": s["status"]})
    sid = c.execute("INSERT INTO sessions(user_id,book_id,chapter_id,mode) VALUES (?,?,?,?)", [USER, x.book_id, x.chapter_id, x.mode]).lastrowid if q else None
    draft = ""
    if x.mode == "chapter" and q:
        r = c.execute("SELECT sentence_id,draft FROM chapter_progress WHERE user_id=? AND chapter_id=?", [USER, x.chapter_id]).fetchone()
        draft = r["draft"] if r and r["sentence_id"] == q[index]["id"] else ""
    b = one(c, "SELECT title,author FROM books WHERE id=?", [x.book_id], "Book")
    return {"session_id": sid, "queue": q, "index": index, "draft": draft, "book": dict(b)}


@app.get("/api/practice/item/{sid}", dependencies=[api])
def item(sid: int, c=C):
    s = one(c, f"""SELECT s.*,ch.title chapter,ch.id cid,sa.status astatus,sa.confidence FROM sentences s JOIN chapters ch ON ch.id=s.chapter_id
        JOIN sentence_audio sa ON sa.sentence_id=s.id AND {PLAYABLE} WHERE s.id=?""", [sid], "Sentence")
    a = c.execute("SELECT * FROM sentence_audio WHERE sentence_id=?", [sid]).fetchone()
    p = c.execute("SELECT status,attempts,best_accuracy FROM sentence_progress WHERE user_id=? AND sentence_id=?", [USER, sid]).fetchone()
    segs, _ = segments(c, sid)
    return {"id": sid, "chapter_id": s["cid"], "chapter": s["chapter"], "page": s["page"], "words": len(tokenize(s["text"])),
            "duration": round(sum(e - b for _, b, e in segs), 2), "uncertain": s["astatus"] == "review",
            "wording": wording_hint(c, sid),
            "phrases": phrases(c, s["text"], a), "progress": dict(p) if p else None}


def narration_row(c, sid):
    n = c.execute("SELECT * FROM narration WHERE sentence_id=?", [sid]).fetchone()
    return n, json.loads(n["diffs_json"]) if n else []


def wording_hint(c, sid):
    """Counts only. The words themselves are never sent before an answer."""
    n, d = narration_row(c, sid)
    if not n or not d or n["status"] == "match":
        return None
    return {"status": n["status"], **{k: sum(x["kind"] == k for x in d) for k in ("omitted", "added", "changed")}}


class Submit(BaseModel):
    sentence_id: int
    session_id: int | None = None
    typed: str = Field(max_length=6000)
    attempt_no: int = Field(1, ge=1)
    duration_ms: int = Field(0, ge=0)
    replays: int = Field(0, ge=0)
    local_date: date
    mode: str = "chapter"


@app.post("/api/practice/submit", dependencies=[api])
def submit(x: Submit, c=C):
    s = one(c, "SELECT * FROM sentences WHERE id=?", [x.sentence_id], "Sentence")
    pr = db.prefs(c)
    r = check(s["text"], x.typed, Rules(pr["mode"], pr["punctuation"], pr["capitalization"], pr["accents"]), s["small_caps"])
    n, diffs = narration_row(c, s["id"])
    r = separate(r, s["text"], diffs)
    refs = {"text": s["text"], "page": s["page"], "spoken": {"status": n["status"], "text": n["transcript"], "diffs": diffs, "decided_by": n["decided_by"]}
            if n and diffs and n["status"] != "match" else None}
    if r["narration_only"]:     # the narrator's words, typed correctly: not a mistake, but the page still has to be written
        c.execute("UPDATE sessions SET last_at=datetime('now') WHERE id=?", [x.session_id])
        if x.mode == "chapter":
            c.execute("UPDATE chapter_progress SET draft=?,updated_at=datetime('now') WHERE user_id=? AND chapter_id=? AND sentence_id=?", [x.typed, USER, s["chapter_id"], s["id"]])
        return {**r, **refs, "out_of_tries": False}
    aid = c.execute("""INSERT INTO attempts(user_id,session_id,sentence_id,attempt_no,typed,correct,accuracy,mode,duration_ms,replays,local_date)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)""", [USER, x.session_id, s["id"], x.attempt_no, x.typed, r["correct"], r["accuracy"], pr["mode"],
                                          min(x.duration_ms, 600_000), x.replays, x.local_date.isoformat()]).lastrowid
    c.execute("UPDATE sessions SET last_at=datetime('now') WHERE id=?", [x.session_id])
    today = x.local_date
    missed = set()
    for e in r["errors"]:
        key = e["expected"].lower() if e["type"] in VOCAB_TYPES and e["expected"].lower() not in r["unheard"] else None
        c.execute("INSERT INTO spelling_errors(attempt_id,user_id,sentence_id,type,typed,expected,word_key) VALUES (?,?,?,?,?,?,?)",
                  [aid, USER, s["id"], e["type"], e["typed"], e["expected"], key])
        if key and key not in missed:
            missed.add(key)
            c.execute("""INSERT INTO vocabulary(user_id,book_id,word_key,word,sentence_id,mistakes,due_date) VALUES (?,?,?,?,?,1,?)
                ON CONFLICT(user_id,book_id,word_key) DO UPDATE SET mistakes=mistakes+1,due_date=excluded.due_date,repetitions=0,interval_days=0,
                ease=MAX(1.3,ease-0.2)""", [USER, s["book_id"], key, e["expected"], s["id"], today.isoformat()])
    if r["correct"]:
        c.execute("UPDATE spelling_errors SET corrected_at=datetime('now') WHERE user_id=? AND sentence_id=? AND corrected_at IS NULL AND attempt_id!=?", [USER, s["id"], aid])
    if x.attempt_no == 1:   # words spelled correctly from memory count as reviews when they were due
        good = {i["expected"].lower() for i in r["items"] if i["type"] == "ok"} - missed
        for v in c.execute("SELECT * FROM vocabulary WHERE user_id=? AND book_id=?", [USER, s["book_id"]]).fetchall():
            if v["word_key"] in good:
                c.execute("UPDATE vocabulary SET successes=successes+1 WHERE id=?", [v["id"]])
                if v["due_date"] <= today.isoformat():
                    apply_sm2(c, v, 4, today)
    out_of_tries = not r["correct"] and pr["max_attempts"] and x.attempt_no >= pr["max_attempts"]
    set_progress(c, s["id"], "completed" if r["correct"] else "missed" if out_of_tries else "attempted", r["accuracy"], not r["correct"])
    if x.mode == "chapter":
        c.execute("UPDATE chapter_progress SET draft='',updated_at=datetime('now') WHERE user_id=? AND chapter_id=?", [USER, s["chapter_id"]])
    return {**r, **refs, "out_of_tries": bool(out_of_tries)}


def apply_sm2(c, v, q, today):
    n = sm2(v["ease"], v["interval_days"], v["repetitions"], q, today)
    c.execute("UPDATE vocabulary SET ease=?,interval_days=?,repetitions=?,due_date=?,last_reviewed=? WHERE id=?",
              [n["ease"], n["interval_days"], n["repetitions"], n["due_date"], today.isoformat(), v["id"]])
    return n


def set_progress(c, sid, status, acc=None, wrong=False):
    c.execute("""INSERT INTO sentence_progress(user_id,sentence_id,status,attempts,first_accuracy,best_accuracy,ever_wrong,updated_at)
        VALUES (?,?,?,?,?,?,?,datetime('now')) ON CONFLICT(user_id,sentence_id) DO UPDATE SET
        status=CASE WHEN sentence_progress.status='completed' THEN 'completed' ELSE excluded.status END,
        attempts=attempts+excluded.attempts, first_accuracy=COALESCE(first_accuracy,excluded.first_accuracy),
        best_accuracy=MAX(COALESCE(best_accuracy,0),COALESCE(excluded.best_accuracy,0)),
        ever_wrong=MAX(ever_wrong,excluded.ever_wrong), updated_at=datetime('now')""",
              [USER, sid, status, 1 if acc is not None else 0, acc, acc, int(wrong)])


class Position(BaseModel):
    sentence_id: int
    draft: str = Field("", max_length=6000)


@app.post("/api/practice/position", dependencies=[api])
def position(x: Position, c=C):
    s = one(c, "SELECT chapter_id FROM sentences WHERE id=?", [x.sentence_id], "Sentence")
    c.execute("""INSERT INTO chapter_progress(user_id,chapter_id,sentence_id,draft,updated_at) VALUES (?,?,?,?,datetime('now'))
        ON CONFLICT(user_id,chapter_id) DO UPDATE SET sentence_id=excluded.sentence_id,draft=excluded.draft,updated_at=excluded.updated_at""",
              [USER, s["chapter_id"], x.sentence_id, x.draft])
    return {"ok": True}


class Sid(BaseModel):
    sentence_id: int


@app.post("/api/practice/skip", dependencies=[api])
def skip(x: Sid, c=C):
    set_progress(c, x.sentence_id, "skipped")
    return {"text": one(c, "SELECT text FROM sentences WHERE id=?", [x.sentence_id], "Sentence")["text"]}


# ---------------------------------------------------------------- vocabulary

VSEL = """SELECT v.*,s.text example,ch.title chapter FROM vocabulary v LEFT JOIN sentences s ON s.id=v.sentence_id
          LEFT JOIN chapters ch ON ch.id=s.chapter_id WHERE v.user_id=? AND v.book_id=?"""


@app.get("/api/books/{book}/vocabulary", dependencies=[api])
def vocabulary(book: int, today: date, due: bool = False, c=C):
    q = VSEL + (" AND v.due_date<=? ORDER BY v.mistakes*1.0/(1+v.successes) DESC,v.due_date LIMIT 30" if due else " ORDER BY v.due_date,v.mistakes DESC")
    out = db.rows(c.execute(q, [USER, book, today.isoformat()] if due else [USER, book]))
    for v in out:
        v.update(lookup(v["word"]), due=v["due_date"] <= today.isoformat())
        v["misspellings"] = [r["typed"] for r in c.execute("""SELECT typed,COUNT(*) n FROM spelling_errors WHERE user_id=? AND word_key=? AND typed!=''
            GROUP BY lower(typed) ORDER BY n DESC LIMIT 4""", [USER, v["word_key"]])]
    return out


class NewWord(BaseModel):
    word: str = Field(min_length=1, max_length=60)
    sentence_id: int
    local_date: date


@app.post("/api/vocabulary", dependencies=[api])
def add_word(x: NewWord, c=C):
    s = one(c, "SELECT * FROM sentences WHERE id=?", [x.sentence_id], "Sentence")
    w = next((t.raw for t in tokenize(s["text"]) if t.raw.lower() == x.word.lower()), None)
    if not w:
        raise HTTPException(422, "That word is not in the sentence")
    c.execute("INSERT OR IGNORE INTO vocabulary(user_id,book_id,word_key,word,sentence_id,due_date) VALUES (?,?,?,?,?,?)",
              [USER, s["book_id"], w.lower(), w, s["id"], x.local_date.isoformat()])
    return {"ok": True}


@app.delete("/api/vocabulary/{vid}", dependencies=[api])
def drop_word(vid: int, c=C):
    c.execute("DELETE FROM vocabulary WHERE id=? AND user_id=?", [vid, USER])
    return {"ok": True}


@app.get("/api/vocabulary/{vid}/clip", dependencies=[api])
def word_clip(vid: int, c=C):
    """The word itself, cut from the narration."""
    v = one(c, "SELECT * FROM vocabulary WHERE id=?", [vid], "Word")
    a = one(c, "SELECT * FROM sentence_audio WHERE sentence_id=?", [v["sentence_id"]], "Audio")
    s = one(c, "SELECT text FROM sentences WHERE id=?", [v["sentence_id"]], "Sentence")
    target, words = norm_words(v["word"]), norm_words(s["text"])
    t = {i: (f, b, e) for i, f, b, e in json.loads(a["words_json"] or "[]")}
    k = next((i for i in range(len(words)) if words[i:i + len(target)] == target and i in t), None)
    if k is None:
        raise HTTPException(404, "This word could not be isolated in the narration")
    f, b, e = t[k]
    e = max(e, t.get(k + len(target) - 1, t[k])[2])
    nxt = t.get(k + len(target))
    end = min(e + 0.35, nxt[1] + 0.03) if nxt and nxt[0] == f else e + 0.35
    return send_clip(span(c, f, b - 0.1, f, end))


class Review(BaseModel):
    typed: str = Field(max_length=200)
    duration_ms: int = Field(0, ge=0)
    local_date: date


@app.post("/api/vocabulary/{vid}/review", dependencies=[api])
def review(vid: int, x: Review, c=C):
    v = one(c, "SELECT * FROM vocabulary WHERE id=?", [vid], "Word")
    pr = db.prefs(c)
    r = check(v["word"], x.typed, Rules("spelling", accents=pr["accents"] or pr["mode"] == "strict"))
    q = quality(r["correct"], x.duration_ms, len(v["word"]))
    n = apply_sm2(c, v, q, x.local_date)
    c.execute("UPDATE vocabulary SET successes=successes+?,mistakes=mistakes+? WHERE id=?", [int(r["correct"]), int(not r["correct"]), vid])
    c.execute("INSERT INTO reviews(vocabulary_id,typed,correct,quality,duration_ms,local_date) VALUES (?,?,?,?,?,?)",
              [vid, x.typed, int(r["correct"]), q, min(x.duration_ms, 300_000), x.local_date.isoformat()])
    return {"correct": r["correct"], "word": v["word"], "typed": x.typed, **n}


# ---------------------------------------------------------------- progress, settings, backup

@app.get("/api/stats", dependencies=[api])
def stats(today: date, book_id: int, c=C):
    B = "JOIN sentences s ON s.id=a.sentence_id WHERE a.user_id=? AND s.book_id=?"
    p = [USER, book_id]
    t = dict(c.execute(f"""SELECT COUNT(*) attempts, AVG(CASE WHEN attempt_no=1 THEN accuracy END) accuracy,
        AVG(CASE WHEN attempt_no=1 THEN correct END) first_try, COALESCE(SUM(duration_ms),0) ms FROM attempts a {B}""", p).fetchone())
    rv = c.execute("""SELECT COALESCE(SUM(r.duration_ms),0) ms FROM reviews r JOIN vocabulary v ON v.id=r.vocabulary_id WHERE v.user_id=? AND v.book_id=?""", p).fetchone()["ms"]
    days = {r["d"]: dict(r) for r in c.execute(f"""SELECT a.local_date d,COUNT(DISTINCT CASE WHEN correct THEN sentence_id END) sentences,
        AVG(CASE WHEN attempt_no=1 THEN accuracy END) accuracy,SUM(duration_ms) ms FROM attempts a {B} GROUP BY a.local_date""", p)}
    active = set(days) | {r["d"] for r in c.execute("SELECT DISTINCT r.local_date d FROM reviews r JOIN vocabulary v ON v.id=r.vocabulary_id WHERE v.user_id=? AND v.book_id=?", p)}
    streak, d = 0, today if today.isoformat() in active else today - timedelta(days=1)
    while d.isoformat() in active:
        streak, d = streak + 1, d - timedelta(days=1)
    span_ = [(today - timedelta(days=i)).isoformat() for i in range(83, -1, -1)]
    daily = [{"date": x, "sentences": days.get(x, {}).get("sentences", 0), "accuracy": days.get(x, {}).get("accuracy"), "ms": days.get(x, {}).get("ms", 0)} for x in span_]
    words = db.rows(c.execute("""SELECT expected word,word_key,COUNT(*) n,GROUP_CONCAT(DISTINCT typed) typed FROM spelling_errors e JOIN sentences s ON s.id=e.sentence_id
        WHERE e.user_id=? AND s.book_id=? AND word_key IS NOT NULL GROUP BY word_key ORDER BY n DESC,word_key LIMIT 10""", p))
    kinds = db.rows(c.execute("SELECT type,COUNT(*) n FROM spelling_errors e JOIN sentences s ON s.id=e.sentence_id WHERE e.user_id=? AND s.book_id=? GROUP BY type ORDER BY n DESC", p))
    due = c.execute("SELECT COUNT(*) n FROM vocabulary WHERE user_id=? AND book_id=? AND due_date<=?", [*p, today.isoformat()]).fetchone()["n"]
    last = c.execute("""SELECT cp.chapter_id,ch.title FROM chapter_progress cp JOIN chapters ch ON ch.id=cp.chapter_id WHERE cp.user_id=? AND ch.book_id=?
        ORDER BY cp.updated_at DESC LIMIT 1""", p).fetchone()
    wrong = c.execute("SELECT COUNT(*) n FROM sentence_progress p JOIN sentences s ON s.id=p.sentence_id WHERE p.user_id=? AND s.book_id=? AND ever_wrong=1", p).fetchone()["n"]
    return {**book_totals(c, book_id), "attempts": t["attempts"], "accuracy": t["accuracy"], "first_try": t["first_try"], "practice_ms": t["ms"] + rv,
            "streak": streak, "today": days.get(today.isoformat(), {}).get("sentences", 0), "daily": daily, "words": words, "kinds": kinds,
            "due": due, "last_chapter": dict(last) if last else None, "wrong_sentences": wrong, "target": db.prefs(c)["daily_target"]}


@app.get("/api/settings", dependencies=[api])
def get_settings(c=C):
    return db.prefs(c)


@app.put("/api/settings", dependencies=[api])
def put_settings(x: dict, c=C):
    cur = db.prefs(c)
    for k, v in x.items():
        d = db.DEFAULT_PREFS.get(k)
        if d is None or (isinstance(d, bool) != isinstance(v, bool)) or (isinstance(d, (int, float)) and not isinstance(v, (int, float))) \
                or (isinstance(d, (str, dict)) and type(d) is not type(v)):
            raise HTTPException(422, f"Invalid value for {k}")
        cur[k] = v
    if cur["mode"] not in ("strict", "spelling") or not 0.25 <= cur["speed"] <= 2 or not 0 <= cur["volume"] <= 1:
        raise HTTPException(422, "Invalid setting")
    c.execute("INSERT OR REPLACE INTO preferences(user_id,json) VALUES (?,?)", [USER, json.dumps(cur)])
    return cur


@app.get("/api/backup", dependencies=[api])
def backup():
    """A consistent copy of the database: text, timings, progress, vocabulary. Audio is not included."""
    p = Path(tempfile.mkdtemp()) / "earshot-backup.db"
    bk.create(dest=p)
    return FileResponse(p, filename=p.name, media_type="application/octet-stream", background=BackgroundTask(shutil.rmtree, p.parent, True))


@app.post("/api/restore", dependencies=[api])
async def restore(request: Request, check_only: bool = False):
    """Verify an uploaded backup and, unless check_only, replace the database with it after making a safety copy."""
    d = Path(tempfile.mkdtemp())
    try:
        with open(d / "upload.db", "wb") as f:
            async for chunk in request.stream():
                f.write(chunk)
        return bk.inspect(d / "upload.db") if check_only else bk.restore(d / "upload.db")
    except bk.BadBackup as e:
        raise HTTPException(422, str(e))
    finally:
        shutil.rmtree(d, ignore_errors=True)


@app.get("/api/system", dependencies=[api])
def system(c=C):
    """What the Settings page shows about this installation."""
    fs = c.execute("SELECT filename,path FROM audio_files UNION ALL SELECT filename,path FROM documents").fetchall()
    copies = sorted(bk.DIR.glob("*.db"))
    return {"schema": c.execute("PRAGMA user_version").fetchone()[0], "data_dir": str(config.DATA_DIR), "ffmpeg": bool(shutil.which("ffmpeg") and shutil.which("ffprobe")),
            "missing": [f["filename"] for f in fs if not Path(f["path"]).exists()], "backups": len(copies), "last_backup": copies[-1].name if copies else None}


@app.get("/api/health")
def health():
    return {"ok": True}


dist = config.ROOT / "frontend" / "dist"
if dist.exists():
    app.mount("/", StaticFiles(directory=dist, html=True), name="web")
