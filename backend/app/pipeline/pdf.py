"""PDF text extraction: chapters, paragraphs and sentences, with OCR fallback for scanned pages.

Wording, spelling and punctuation are preserved exactly. Only non-prose is dropped: running
headers and footers, page numbers, watermark lines, citation superscripts and footnote blocks.
Everything dropped is reported so it can be reviewed.
"""
from __future__ import annotations

import re
import subprocess
import tempfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from .sentences import split_sentences

FRONT_BACK = re.compile(r"^(title page|cover|copyright|contents|table of contents|acknowledge?ments|endnotes|notes|"
                        r"about the author|index|bibliography|dedication|also by.*|praise.*|permissions.*)$", re.I)
WATERMARK = re.compile(r"^(www\.)?[\w-]+\.(com|org|net|info|io)$", re.I)


@dataclass
class Line:
    page: int
    x0: float
    x1: float
    y0: float
    y1: float
    text: str
    size: float
    bold: bool
    caps_run: str = ""      # small-caps opening ("THE TRAIN LEFT AT NOON")
    marker: bool = False    # starts with a footnote marker


@dataclass
class Para:
    text: str
    kind: str  # body | heading
    page: int
    caps_run: str = ""


@dataclass
class Chapter:
    title: str
    page_start: int
    page_end: int
    front_back: bool
    paras: list[Para] = field(default_factory=list)


def _clean(s: str) -> str:
    return re.sub(r"[ \t\u00a0\u200b]+", " ", s.replace("\u00ad", ""))


def ocr_page(page) -> str:
    with tempfile.TemporaryDirectory() as d:     # a named temporary file cannot be reopened on Windows
        f = str(Path(d) / "page.png")
        page.get_pixmap(dpi=300).save(f)
        r = subprocess.run(["tesseract", f, "-", "--psm", "1"], capture_output=True, text=True, encoding="utf-8")
    return r.stdout if r.returncode == 0 else ""


def body_size(doc) -> float:
    c: Counter = Counter()
    for p in doc:
        for b in p.get_text("dict")["blocks"]:
            for l in b.get("lines", []):
                for s in l["spans"]:
                    c[round(s["size"], 1)] += len(s["text"])
    return c.most_common(1)[0][0] if c else 12.0


def page_lines(page, no: int, body: float) -> list[Line]:
    out = []
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            spans = [s for s in l["spans"] if s["text"]]
            kept, marker = [], False
            for i, s in enumerate(spans):
                t = s["text"].strip()
                small = s["size"] < body * 0.85
                note = bool(re.fullmatch(r"[*†‡]?\d{0,3}[,;]?|[*†‡]+", t)) and t != ""
                if small and note:
                    if not kept:
                        marker = True
                    continue
                kept.append(s)
            text = _clean("".join(s["text"] for s in kept))
            if not text.strip():
                continue
            size = max(kept, key=lambda s: len(s["text"]))["size"]
            caps = ""
            if any(s["size"] >= body * 0.95 for s in kept) or size < body * 0.95:
                for s in kept:
                    letters = [c for c in s["text"] if c.isalpha()]
                    if s["size"] < body * 0.85 and letters and all(c.isupper() for c in letters):
                        caps += s["text"]
            out.append(Line(no, l["bbox"][0], l["bbox"][2], l["bbox"][1], l["bbox"][3], text, size,
                            all(s["flags"] & 16 for s in kept), caps.strip(), marker))
    # Justified lines can be stored as separate word fragments on one baseline; put them back together.
    out.sort(key=lambda l: (l.y1, l.x0))
    merged: list[Line] = []
    for l in out:
        m = merged[-1] if merged else None
        if m and abs(m.y1 - l.y1) < 3 and l.x0 > m.x1 - 1:
            m.text = m.text.rstrip() + " " + l.text.lstrip()
            m.x1, m.y0 = l.x1, min(m.y0, l.y0)
            m.caps_run = (m.caps_run + " " + l.caps_run).strip()
        else:
            merged.append(l)
    return merged


def join_line(acc: str, nxt: str) -> str:
    acc, nxt = acc.rstrip(), nxt.strip()
    if not acc:
        return nxt
    # Typeset hyphens at a line end belong to compounds ("self-/reflection"); dashes join tightly.
    if re.search(r"\w-$", acc) or acc.endswith(("—", "–")) or nxt.startswith(("—", "–")):
        return acc + nxt
    return acc + " " + nxt


def extract(path: Path) -> dict:
    doc = pymupdf.open(path)
    if doc.needs_pass:
        raise ValueError("This PDF is password protected. Remove the password and import it again.")
    body = body_size(doc)
    issues: list[dict] = []
    pages: list[list[Line]] = []
    ocr_pages = []
    for i, p in enumerate(doc):
        lines = page_lines(p, i + 1, body)
        if not lines and p.get_images():
            covers = any((r := im["bbox"]) and (r[2] - r[0]) * (r[3] - r[1]) > 0.5 * p.rect.width * p.rect.height
                         for im in p.get_image_info())
            txt = ocr_page(p) if covers else ""
            if len(txt.split()) > 40:  # a page of scanned prose, not an illustration
                ocr_pages.append(i + 1)
                for k, block in enumerate(re.split(r"\n\s*\n", txt)):
                    for j, t in enumerate(x for x in block.split("\n") if x.strip()):
                        lines.append(Line(i + 1, 92 if j == 0 else 77, 535, k * 60 + j * 18, k * 60 + j * 18 + 16,
                                          _clean(t), body, False))
        pages.append(lines)
    if ocr_pages:
        issues.append({"type": "ocr", "detail": f"{len(ocr_pages)} scanned pages were read with OCR and need checking",
                       "pages": ocr_pages})

    # Repeated header / footer lines
    edge: Counter = Counter()
    for ls in pages:
        for l in {re.sub(r"\d+", "#", l.text.strip()) for l in ls[:2] + ls[-2:]}:
            edge[l] += 1
    running = {t for t, n in edge.items() if n >= max(4, len(pages) * 0.05) and len(t) < 90}

    # Chapters from the outline; otherwise from large headings
    toc = [(t[1].strip(), t[2]) for t in doc.get_toc() if t[0] == 1 and t[2] > 0]
    if len(toc) < 2:
        toc, last = [], 0
        for ls in pages:
            big = [l for l in ls[:6] if l.size > body * 1.25]
            if big and big[0].page != last:
                last = big[0].page
                toc.append((" ".join(l.text.strip() for l in big), last))
        issues.append({"type": "outline", "detail": "No PDF outline; chapters were inferred from large headings"})
    if not toc:
        toc = [(doc.metadata.get("title") or "Whole book", 1)]

    dropped = defaultdict(list)
    margin = Counter(round(l.x0) for ls in pages for l in ls).most_common(1)[0][0]
    right = Counter(round(l.x1) for ls in pages for l in ls).most_common(1)[0][0]
    chapters = []
    for ci, (title, p0) in enumerate(toc):
        p1 = (toc[ci + 1][1] - 1) if ci + 1 < len(toc) else len(pages)
        ch = Chapter(title, p0, max(p0, p1), bool(FRONT_BACK.match(title)))
        cur: Para | None = None
        prev: Line | None = None
        n_in_para = 0
        in_note = False  # kept across pages: a long footnote continues at the top of the next page
        for pn in range(p0, ch.page_end + 1):
            for l in pages[pn - 1]:
                t = l.text.strip()
                if re.sub(r"\d+", "#", t) in running or WATERMARK.match(t):
                    dropped["header_footer"].append((pn, t))
                    continue
                if re.fullmatch(r"\d{1,4}", t) and (l.y0 < 60 or l.y0 > 720):
                    dropped["page_number"].append((pn, t))
                    continue
                if l.marker and l.size < body * 0.85:
                    in_note = True
                if in_note and l.size < body * 0.85:
                    dropped["footnote"].append((pn, t))
                    continue
                in_note = False
                head = l.bold or l.size > body * 1.2
                if head:
                    same = (cur and cur.kind == "heading" and prev and prev.page == l.page
                            and l.y0 - prev.y0 < prev.size * 2 and abs(prev.size - l.size) < 1 and prev.bold == l.bold)
                    if same:
                        cur.text = join_line(cur.text, t)
                    else:
                        cur = Para(t, "heading", pn)
                        ch.paras.append(cur)
                    prev = l
                    continue
                new = cur is None or cur.kind == "heading" or prev is None
                if not new:
                    dx = l.x0 - prev.x0
                    if dx > 6:
                        new = True
                    elif dx < -6:
                        new = n_in_para > 1  # leaving a block quote; a first-line indent keeps going
                        if not new and l.page == prev.page and l.y0 - prev.y0 > l.size * 1.7:
                            new = True
                    elif l.page == prev.page and l.y0 - prev.y0 > l.size * 1.7:
                        new = True
                    elif (l.x0 > margin + 8 and re.search(r"[.!?…”:]$", prev.text.strip())
                          and (prev.x1 < right - 30 or prev.x1 > right - 5)):
                        new = True  # consecutive one-line paragraphs of dialogue
                    if new and t[0].islower() and not re.search(r"[.!?…”:]$", prev.text.strip()):
                        new = False  # verse or a paragraph continued across a page
                if not re.search(r"\w", t):
                    dropped["ornament"].append((pn, t))
                    continue
                if new:
                    cur = Para(t, "body", pn, l.caps_run)
                    ch.paras.append(cur)
                    n_in_para = 1
                else:
                    if l.caps_run and cur.caps_run and cur.text.endswith(cur.caps_run):
                        cur.caps_run += " " + l.caps_run
                    cur.text = join_line(cur.text, t)
                    n_in_para += 1
                prev = l
        chapters.append(ch)

    result, seen = [], Counter()
    for ch in chapters:
        sents = []
        for pi, para in enumerate(ch.paras):
            caps_left = 0
            if para.caps_run:
                for w in para.text.split():
                    if any(c.islower() for c in w):
                        break
                    caps_left += 1
            parts = [para.text] if para.kind == "heading" else split_sentences(para.text)
            for k, s in enumerate(parts):
                sents.append({"text": s, "kind": para.kind, "para": pi, "page": para.page,
                              "small_caps": min(caps_left, len(s.split()))})
                caps_left = max(0, caps_left - len(s.split()))
                if para.kind == "body" and len(s) > 60 and not ch.front_back:
                    seen[s] += 1
        result.append({"title": ch.title, "page_start": ch.page_start, "page_end": ch.page_end,
                       "front_back": ch.front_back, "sentences": sents})
        if not ch.front_back and not sents:
            issues.append({"type": "empty_chapter", "detail": f"No text found in “{ch.title}”"})
    dup = [s for s, n in seen.items() if n > 1]
    if dup:
        issues.append({"type": "duplicate_text", "detail": f"{len(dup)} long sentences occur more than once", "examples": dup[:5]})
    allt = " ".join(s["text"] for c in result for s in c["sentences"])
    bad = allt.count("\ufffd") + len(re.findall(r"[\ue000-\uf8ff]", allt))
    if bad:
        issues.append({"type": "encoding", "detail": f"{bad} characters could not be decoded"})
    return {"title": doc.metadata.get("title") or path.stem, "author": doc.metadata.get("author") or "",
            "pages": len(doc), "chapters": result, "issues": issues, "ocr_pages": ocr_pages,
            "dropped": {k: {"count": len(v), "examples": [f"p. {p}: {t[:80]}" for p, t in v[:6]]} for k, v in dropped.items()}}
