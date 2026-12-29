# Earshot

**Turn a book and its audiobook into a spelling and listening course.**

Earshot plays an audiobook one sentence at a time. You write what you hear, and it checks every word against the printed book. The words you miss come back for revision until you know them.

It runs on your own computer and opens in your web browser. There is no account, subscription or paid API, and your books are not uploaded anywhere.

> **No book or audiobook is included in this repository.** You bring your own. See [Why no book is included](#why-no-book-is-included).

## Why Earshot is worth using

Dictation trains listening, spelling, vocabulary and concentration together, but doing it by hand is tedious: find the sentence, pause, rewind, compare, note the mistakes. Earshot does that work, so you only listen and write.

- **You learn from a book you chose.** The sentences come from real, connected prose, read by a professional narrator, not from isolated examples.
- **The printed book is the authority.** Speech recognition is used only to find where each sentence is spoken. It never supplies the spelling.
- **It is strict where it matters.** Every word must be present, in order, and spelled exactly. "Almost right" is not accepted, however similar the sentence looks.
- **It is fair where it matters.** Narrators sometimes change a word. If you write what the narrator said, Earshot says so and does not count it as a mistake.
- **It admits uncertainty.** Sentences it could not match reliably go to a review screen. They are never silently marked as verified.
- **It keeps your work.** Answers, position and even a half-written sentence are saved as you go.
- **It is private.** Your books, audio and progress stay on your computer.

## What it does

### Practice
- Plays the next sentence by itself after a correct answer; a wrong answer stays open for another try.
- Unlimited replay, adjustable speed, loop, and phrase-by-phrase playback for long sentences.
- Marks misspelled, missing, extra and misplaced words, wrong word forms, sound-alikes and apostrophes separately.
- Punctuation, capitals and accents can each be switched on or off. **Strict** requires all of them.
- Keyboard shortcuts for everything, which you can change.

### Revision
- Collects the words you misspell, with meaning, pronunciation, the sentence and what you wrote.
- Brings them back with SM-2 spaced repetition.
- Practice sets from difficult words, earlier mistakes, random sentences or finished chapters.

### Matching a book to its audio
- Accepts one PDF and any number of audio files. Files may be cut anywhere, even in the middle of a chapter or sentence.
- Finds chapters and sentences in the PDF and leaves out page numbers, headers and footnotes.
- Locates every sentence in the audio, and reports text without audio and audio without text.
- Compares the narration with the page using two unrelated speech models, and gives each sentence one of three statuses: *verified match*, *narration differs from printed text*, or *requires manual review*.
- A review screen shows the page, text, confidence, reason and waveform, so you can listen, correct the times and approve.

### Looking after your data
- Checked backups, restore from inside the app, and automatic daily copies.
- Damaged backups are refused.
- Original files are opened read-only and never changed.
- Light and dark themes, and a layout that also fits a phone screen.

## Tested on a real book

Measured with one 417-page book and its 15.7-hour audiobook in 18 files:

| Check | Result |
|---|---|
| Sentences located automatically | 8,823 of 8,884 (55 sent to review, 6 not in the recording) |
| Wrong decisions when correct and faulty answers were tried on all 8,884 sentences | 0 |
| Automated tests | 94 of 94 |
| Browser walkthrough | 23 of 23 |

This is one book, and the timing was checked automatically, not by a person listening to every clip. Other books may do better or worse. No study has measured how much learners improve with Earshot. Details are in the [test report](docs/TEST_RESULTS.md).

## Why no book is included

Earshot was developed with a commercially published book and its audiobook. They are not here, and neither is anything made from them:

- **Copyright.** The text and the recording belong to their author, publisher and narrator. Owning a copy lets me use it; it does not let me publish it.
- **The processed data is also the book.** Earshot's database contains the full text of every sentence, and its cache contains transcripts and audio clips. Sharing them would amount to sharing the book.
- **Privacy.** The same database holds personal practice history.

`.gitignore` therefore blocks the `data` folder, PDFs, audio and database files. The sentences in the automated tests are made up for testing.

**Use only material you are entitled to use**, for example a book and audiobook you bought, where your local law and the licence allow it. For something free, [Project Gutenberg](https://www.gutenberg.org/) and [LibriVox](https://librivox.org/) offer public-domain books and recordings; check the rules for your country. The book must be a PDF. Please do not put copyrighted books, audio or an Earshot database in issues or pull requests.

## Install

### Windows

1. On this page choose **Code**, **Download ZIP**, then extract it.
2. Double-click `Install Earshot.bat` and follow the questions.
3. Earshot opens at `http://127.0.0.1:8765`.

You need Windows 10 or 11 (64-bit), Python 3.12 to 3.14 and FFmpeg; the installer offers to install the last two. See the [Windows guide](docs/WINDOWS.md).

**The installer has not been tested on Windows itself**, only on Linux with the Windows builds of Python and FFmpeg under Wine.

### Linux and macOS

Only Linux was tested. You need Python 3.12 or newer, `ffmpeg`, and `tesseract` for scanned PDFs.

```bash
# macOS:          brew install python ffmpeg tesseract
# Debian/Ubuntu:  sudo apt install python3-venv ffmpeg tesseract-ocr
./start.sh
```

Open http://127.0.0.1:8000. There is also a `docker compose up --build` setup, which is untested.

## Add your first book

In the browser: **Library**, **Add a book**, then drop the PDF and all its audio files together.

Or from the command line, which refers to your files without copying them (Linux paths shown):

```bash
cd backend
../.venv/bin/python -m app.cli import --title "My book" book.pdf part-01.m4b part-02.m4b
```

The first import downloads the speech models once (about 1.1 GB). A full-length audiobook can take hours to process on an ordinary computer; practice is immediate afterwards.

## How it works

| Part | Technology |
|---|---|
| Interface | React, TypeScript, Vite |
| Server | Python, FastAPI |
| Storage | SQLite |
| PDF text | PyMuPDF, with Tesseract for scanned pages |
| Speech recognition, on your computer | NVIDIA Parakeet and Whisper small.en |
| Audio | FFmpeg |
| Dictionary | WordNet and the CMU Pronouncing Dictionary |

[How processing works](docs/PROCESSING.md) explains the matching and lists the licences of the models and dictionaries.

## Limitations

- English only.
- A "verified match" set automatically means no difference was detected, not that a person listened.
- One learner per installation; two computers cannot be synchronised.
- Not tested on Windows itself, macOS, Safari, Firefox or real phones.

The full list is in [Known limitations](docs/KNOWN_LIMITATIONS.md).

## Documents

- [User guide](docs/USER_GUIDE.md)
- [Windows installation](docs/WINDOWS.md)
- [Backup, restore and moving to another computer](docs/BACKUP_AND_MOVE.md)
- [How processing works](docs/PROCESSING.md)
- [Database](docs/DATABASE.md)
- [Test report](docs/TEST_RESULTS.md)

## Development

```bash
cd backend
../.venv/bin/python -m pip install -r requirements-dev.txt
../.venv/bin/python -m pytest -q tests
```

The built interface is in `frontend/dist`, so Node.js is needed only to change it (`cd frontend && npm ci && npm run build`). Settings that can be changed through the environment are in `.env.example`.

## Licence

Copyright (C) 2026 [esysss](https://github.com/esysss)

Earshot is free software under the [GNU Affero General Public License, version 3](LICENSE) (AGPL-3.0-only). You may use, study, change and share it. If you distribute a changed version, or let others use one over a network, you must offer them its source code under the same licence. It comes without any warranty.

The fonts and libraries included in the built interface keep their own licences, listed in [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt). The licence covers Earshot only. It gives no rights to any book or audiobook you use with it.
