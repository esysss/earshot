"""Import pipeline: probe -> extract PDF -> transcribe -> align -> build the virtual audiobook.

Each stage is idempotent and transcripts are cached by file hash, so a retry continues where it stopped.
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from ..db import connect, rows
from . import align as al
from . import asr, audio, mend, narration, pdf


class Reporter:
    def __init__(self, c, job_id):
        self.c, self.id = c, job_id

    def __call__(self, stage, progress, message=""):
        with self.c:
            self.c.execute("UPDATE jobs SET stage=?,progress=?,message=?,updated_at=datetime('now') WHERE id=?",
                           [stage, round(progress, 4), message, self.id])


def run(job_id: int) -> None:
    c = connect()
    job = c.execute("SELECT * FROM jobs WHERE id=?", [job_id]).fetchone()
    rep = Reporter(c, job_id)
    book = job["book_id"]
    with c:
        c.execute("UPDATE books SET status='processing' WHERE id=?", [book])
    probe_files(c, book, rep)
    extract_pdf(c, book, rep)
    transcribe_files(c, book, rep)
    rep("align", 0.95, "Matching the PDF to the narration")
    align_book(c, book)
    rep("narration", 0.96, "Comparing the narrator's words with the page")
    r = narration.analyse(c, book, listen=True, progress=lambda x: rep("narration", 0.96 + 0.035 * x, "Listening again where the wording differs"))
    if r["error"]:
        print("Second recogniser unavailable, unclear sentences were left for review:", r["error"], flush=True)
    with c:
        c.execute("UPDATE books SET status='review' WHERE id=?", [book])
    rep("done", 1.0, "Ready for your check")


def files(c, book):
    return c.execute("SELECT * FROM audio_files WHERE book_id=? ORDER BY seq,id", [book]).fetchall()


def probe_files(c, book, rep):
    fs = files(c, book)
    for i, f in enumerate(fs):
        rep("probe", 0.02 * i / max(1, len(fs)), f"Reading {f['filename']}")
        if f["codec"]:
            continue
        try:
            p = audio.probe(Path(f["path"]))
        except audio.AudioError as e:
            with c:
                c.execute("UPDATE audio_files SET status='failed',error=? WHERE id=?", [str(e), f["id"]])
            continue
        with c:
            c.execute("""UPDATE audio_files SET codec=?,sample_rate=?,channels=?,bitrate=?,duration=?,tags_json=?,
                         tag_seq=?,tag_total=?,status='probed',error=NULL WHERE id=?""",
                      [p["codec"], p["sample_rate"], p["channels"], p["bitrate"], p["duration"], json.dumps(p["tags"]),
                       p["track"], p["track_total"], f["id"]])
            c.execute("DELETE FROM audio_markers WHERE audio_file_id=?", [f["id"]])
            c.executemany("INSERT INTO audio_markers(audio_file_id,title,start,\"end\") VALUES (?,?,?,?)",
                          [(f["id"], m["title"], m["start"], m["end"]) for m in p["markers"]])


def extract_pdf(c, book, rep):
    if c.execute("SELECT 1 FROM chapters WHERE book_id=?", [book]).fetchone():
        return  # text already imported; edits and progress are attached to it
    rep("pdf", 0.03, "Extracting chapters and sentences from the PDF")
    d = c.execute("SELECT * FROM documents WHERE book_id=?", [book]).fetchone()
    if not d:
        raise RuntimeError("This book has no PDF yet")
    x = pdf.extract(Path(d["path"]))
    with c:
        c.execute("UPDATE documents SET pages=?,report_json=? WHERE id=?",
                  [x["pages"], json.dumps({"issues": x["issues"], "dropped": x["dropped"], "ocr_pages": x["ocr_pages"]}), d["id"]])
        c.execute("UPDATE books SET author=CASE WHEN author='' THEN ? ELSE author END WHERE id=?", [x["author"], book])
        pos = 0
        for i, ch in enumerate(x["chapters"]):
            cid = c.execute("INSERT INTO chapters(book_id,position,title,page_start,page_end,included) VALUES (?,?,?,?,?,?)",
                            [book, i, ch["title"], ch["page_start"], ch["page_end"], 0 if ch["front_back"] else 1]).lastrowid
            for s in ch["sentences"]:
                c.execute("""INSERT INTO sentences(book_id,chapter_id,position,kind,paragraph,page,text,original_text,small_caps,word_count)
                             VALUES (?,?,?,?,?,?,?,?,?,?)""",
                          [book, cid, pos, s["kind"], s["para"], s["page"], s["text"], s["text"], s["small_caps"], len(s["text"].split())])
                pos += 1


def transcribe_files(c, book, rep):
    fs = [f for f in files(c, book) if f["status"] != "failed"]
    total = sum(f["duration"] for f in fs) or 1
    done = 0.0
    for k, f in enumerate(fs):
        def prog(x, f=f, k=k, done=done):
            rep("transcribe", 0.05 + 0.9 * (done + x * f["duration"]) / total, f"Listening to file {k + 1} of {len(fs)}")
        prog(0)
        try:
            r = asr.transcribe(Path(f["path"]), f["sha256"], prog)
            short = f["duration"] - r["duration"]
            err = f"Decoded audio is {short:.0f} s shorter than the header says; the file may be damaged" if short > 3 else None
            with c:
                c.execute("UPDATE audio_files SET status='transcribed',error=?,words=? WHERE id=?", [err, len(r["words"]), f["id"]])
        except audio.AudioError as e:
            with c:
                c.execute("UPDATE audio_files SET status='failed',error=? WHERE id=?", [str(e), f["id"]])
        done += f["duration"]


def load_audio(fs):
    words, envs = [], []
    for f in fs:
        j, e = asr.cache_paths(f["sha256"])
        words.append(json.loads(j.read_text(encoding="utf-8"))["words"])
        envs.append(np.load(e))
    return words, envs


def align_book(c, book):
    fs = [f for f in files(c, book) if f["status"] == "transcribed"]
    if not fs:
        raise RuntimeError("None of the audio files could be read")
    words, envs = load_audio(fs)
    sents = rows(c.execute("SELECT s.*,ch.included FROM sentences s JOIN chapters ch ON ch.id=s.chapter_id WHERE s.book_id=? "
                           "AND s.kind!='excluded' ORDER BY s.position", [book]))
    pos = al.content_order(words, sents)
    r = al.align(sents, words, envs, [f["duration"] for f in fs])
    verified = {x["sentence_id"] for x in c.execute(
        "SELECT sentence_id FROM sentence_audio sa JOIN sentences s ON s.id=sa.sentence_id WHERE s.book_id=? AND sa.status='verified'", [book])}
    with c:
        for s, a in zip(sents, r["sentences"]):
            if s["id"] not in verified:
                save_alignment(c, s["id"], a, fs)
        for f, p, o in zip(fs, pos, r["coverage"]["files"]):
            c.execute("UPDATE audio_files SET content_pos=?,matched_words=?,words=? WHERE id=?", [p, o["matched"], o["words"], f["id"]])
        cov = r["coverage"]
        for g in cov["audio_only"]:
            g["file_id"], g["end_file_id"] = fs[g.pop("file")]["id"], fs[g.pop("end_file")]["id"]
        for g in cov["pdf_only"]:
            a, b = sents[g.pop("from")], sents[g.pop("to")]
            g.update(chapter_id=a["chapter_id"], sentence_id=a["id"], page=a["page"], to_page=b["page"], included=a["included"])
        cov.pop("files")
        c.execute("UPDATE books SET coverage_json=?,verified_at=NULL WHERE id=?", [json.dumps(cov), book])
        for ch in c.execute("SELECT id FROM chapters WHERE book_id=?", [book]).fetchall():
            m = c.execute("""SELECT AVG(sa.status!='unmatched') r FROM sentences s JOIN sentence_audio sa ON sa.sentence_id=s.id
                             WHERE s.chapter_id=? AND s.kind='body'""", [ch["id"]]).fetchone()["r"]
            c.execute("UPDATE chapters SET match_rate=?, included=CASE WHEN ?<0.3 THEN 0 ELSE included END WHERE id=?", [m, m or 0, ch["id"]])
        mend.mend(c, book)
        rebuild_chapter_audio(c, book)


def save_alignment(c, sid, a, fs):
    seg = a["segments"]
    w = json.dumps([[i, fs[f]["id"], s, e] for i, f, s, e in a["words"]])
    c.execute("""INSERT OR REPLACE INTO sentence_audio(sentence_id,audio_file_id,start,end_file_id,"end",confidence,status,words_json)
                 VALUES (?,?,?,?,?,?,?,?)""",
              [sid, fs[seg[0][0]]["id"] if seg else None, seg[0][1] if seg else None,
               fs[seg[-1][0]]["id"] if seg else None, seg[-1][2] if seg else None, a["confidence"], a["status"], w])


def rebuild_chapter_audio(c, book):
    fs = files(c, book)
    order = {f["id"]: i for i, f in enumerate(fs)}
    c.execute("DELETE FROM chapter_audio WHERE manual=0 AND chapter_id IN (SELECT id FROM chapters WHERE book_id=?)", [book])
    by = defaultdict(list)
    for r in c.execute("""SELECT s.chapter_id,sa.audio_file_id f,sa.start a,sa.end_file_id g,sa."end" b FROM sentence_audio sa
                          JOIN sentences s ON s.id=sa.sentence_id WHERE s.book_id=? AND sa.status IN ('aligned','verified')
                          ORDER BY s.position""", [book]):
        by[r["chapter_id"]].append(r)
    for ch, rs in by.items():
        if len(rs) < 3:
            continue
        a = min(rs, key=lambda r: (order[r["f"]], r["a"]))
        b = max(rs, key=lambda r: (order[r["g"]], r["b"]))
        for p, i in enumerate(range(order[a["f"]], order[b["g"]] + 1)):
            f = fs[i]
            c.execute('INSERT INTO chapter_audio(chapter_id,position,audio_file_id,start,"end") VALUES (?,?,?,?,?)',
                      [ch, p, f["id"], a["a"] if f["id"] == a["f"] else 0, b["b"] if f["id"] == b["g"] else f["duration"]])


def realign_chapter(c, chapter_id, f0, t0, f1, t1):
    """Re-match one chapter against a region the user picked by hand."""
    ch = c.execute("SELECT * FROM chapters WHERE id=?", [chapter_id]).fetchone()
    fs = [f for f in files(c, ch["book_id"]) if f["status"] == "transcribed"]
    ids = [f["id"] for f in fs]
    a, b = ids.index(f0), ids.index(f1)
    if (b, t1) <= (a, t0):
        raise ValueError("The end must come after the start")
    words, envs = load_audio(fs)
    for i in range(len(fs)):
        words[i] = [w for w in words[i] if (i, w[1]) >= (a, t0) and (i, w[1]) <= (b, t1)]
    sents = rows(c.execute("SELECT * FROM sentences WHERE chapter_id=? AND kind!='excluded' ORDER BY position", [chapter_id]))
    r = al.align(sents, words, envs, [f["duration"] for f in fs])
    verified = {x["sentence_id"] for x in c.execute("""SELECT sentence_id FROM sentence_audio sa JOIN sentences s ON s.id=sa.sentence_id
        WHERE s.chapter_id=? AND sa.status='verified'""", [chapter_id])}
    with c:
        for s, x in zip(sents, r["sentences"]):
            if s["id"] not in verified:
                save_alignment(c, s["id"], x, fs)
        ok = np.mean([x["status"] != al.UNMATCHED for x in r["sentences"]])
        c.execute("UPDATE chapters SET match_rate=?,included=1 WHERE id=?", [float(ok), chapter_id])
        mend.mend(c, ch["book_id"])
        rebuild_chapter_audio(c, ch["book_id"])
    narration.analyse(c, ch["book_id"])
    return float(ok)
