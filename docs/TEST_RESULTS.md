# Final test report

Measured on 29 December 2026 (UTC) with a 417-page PDF and its audiobook in 18 M4B files (15.67 hours), which are not part of this repository, on Linux with Python 3.14 and Chromium. **Nothing here was run on Windows itself.**

## Summary

| Area | Result |
|---|---|
| Automated tests | 94 of 94 passed, on Linux and with the Windows build of Python under Wine |
| Browser walkthrough | 23 of 23 checks passed |
| Answer checking, all 8,884 sentences | 0 wrong decisions |
| Original files | 19 of 19 unchanged (SHA-256) |
| Database | integrity check ok, no broken references |
| Backup, restore, restart | passed |
| Windows installer | passed under Wine; not tested on Windows |

## Import

- 18 of 18 files read, none repeated; order agrees with the track tags and, separately, with the spoken text.
- The PDF has a text layer; no page needed OCR. The files contain no chapter markers, so chapters were found from the spoken words.
- 14 narrated chapters. Chapters 2, 5, 7 and 11 each run across two files.
- The title pages, Foreword, Acknowledgements, Endnotes and About the Author have no matching narration and are left out.
- No repeated narration. The one longer passage of narration without PDF text is the closing credit (about 35 seconds, file 18).

| Chapter | Audio (file and time) | Sentences | Matched | To check | No audio |
|---|---|---|---|---|---|
| Opening chapter | 1 0:16–23:49 | 222 | 218 | 3 | 1 |
| Chapter 1 | 2 0:09–67:40 | 590 | 585 | 1 | 4 |
| Chapter 2 | 3 0:11 – 4 38:26 | 742 | 736 | 5 | 1 |
| Chapter 3 | 5 0:09–39:54 | 480 | 475 | 5 | 0 |
| Chapter 4 | 6 0:11–66:33 | 750 | 744 | 6 | 0 |
| Chapter 5 | 7 0:10 – 8 38:14 | 840 | 833 | 7 | 0 |
| Chapter 6 | 9 0:11–30:07 | 328 | 326 | 2 | 0 |
| Chapter 7 | 10 0:11 – 11 48:47 | 907 | 903 | 4 | 0 |
| Chapter 8 | 12 0:11–78:42 | 735 | 734 | 1 | 0 |
| Chapter 9 | 13 0:12–61:23 | 663 | 655 | 8 | 0 |
| Chapter 10 | 14 0:09–65:51 | 584 | 583 | 1 | 0 |
| Chapter 11 | 15 0:11 – 16 70:37 | 1118 | 1110 | 8 | 0 |
| Chapter 12 | 17 0:11–54:02 | 581 | 578 | 3 | 0 |
| Closing chapter | 18 0:08–39:41 | 344 | 343 | 1 | 0 |
| Total | | 8884 | 8823 | 55 | 6 |

The six sentences without audio: four on page 59 (end of chapter 1), one on page 81 about the printed illustration, and the author's signature on page 32. Transcribing the audio around the page 59 and 81 passages again confirmed that this recording does not contain them.

## Wording

| Status | Sentences |
|---|---|
| Verified match (automatic) | 8,646 |
| Narration differs from printed text | 143 |
| Requires manual review | 95 |

The 95 are the 55 uncertain matches, 34 with unclear wording and 6 without audio. None has been approved on the user's behalf. "Verified match (automatic)" means that no difference was detected, not that a person listened.

The earlier figure of about 450 counted every printed word that one speech model did not detect. Most were spacing ("none the less") or mishearings that the second model did not repeat.

**Clip edges.** 31 clip edges cut a word spoken in two parts. They were moved to include the whole word. The repair acts only if the neighbouring spoken words complete the printed word exactly; a second run moves nothing. The changed clips were listened to again by the second model.

## Timing

`backend/checks/timing.py`, after the edge repair: 420 random matched sentences, 30 from every chapter, cut exactly as the app plays them and transcribed again.

- First word found in 419 clips, last word in 418. Mean word difference from the PDF 1.1%, which includes recognition mistakes.
- The three exceptions were examined. "Passersby" was only written as two words. One Bible reference was missed by the first model but heard in full by the second. In one, both models hear "He" where the page has "You"; it is in the review list.

This is an automatic check by the same speech model that made the timings, not a human listening test. The 55 uncertain sentences are outside it.

## Answer checking

`backend/checks/answers.py` typed nine kinds of answer for the 8,884 sentences:

| Answer | Cases | Expected | Wrong decisions |
|---|---|---|---|
| Exact text, Strict | 8,884 | accept | 0 |
| Exact text with plain keyboard quotes, Strict | 8,884 | accept | 0 |
| Lower case without punctuation, Spelling | 8,884 | accept | 0 |
| One letter missing | 8,048 | reject | 0 |
| Two letters swapped | 7,802 | reject | 0 |
| Word missing | 8,435 | reject | 0 |
| Extra word | 8,435 | reject | 0 |
| Word repeated | 8,434 | reject | 0 |
| Two words swapped | 8,434 | reject | 0 |

Counts below 8,884 are sentences too short for that change. Acceptance requires every word to match in order; similarity is used only to word the explanation of a mistake. Punctuation and capitals are separate settings, covered by the automated tests.

## Browser

Chromium, on a copy of the real database: the 55-item queue with chapter, page, confidence and reasons; audio with context; changed times saved and approved, the automatic value kept; undo; wording warning without revealing the text; the narrator's wording not counted as a mistake; typo rejected and still editable; word collected for revision; repeated replay; speed; next sentence plays by itself; backup and restore; damaged backup refused; phone width and dark theme.

**Crash test:** the server was killed half a second after typing and the browser closed. The sentence and unfinished text came back. An earlier run failed this check because typing was saved only after a pause of 0.9 s. It is now saved about every 0.35 s while you type, so a crash can lose at most the last moment of typing.

## Data and backups

- Book text, audio positions and wording decisions had identical checksums in the source database and in the installed copy after restarts.
- Backup, two more answers, restore: the count returned from 50 to 48, and the replaced state was kept as a safety copy.
- A damaged backup was refused and nothing changed.
- Uninstalling left the data folder with all answers.

## Windows installation

PowerShell for Windows does not start under Wine. The scripts were therefore run by PowerShell on Linux with a small stand-in for Windows-only commands, while Python 3.13, every package and FFmpeg were the real Windows builds under Wine.

| Passed | Not covered |
|---|---|
| Clean installation from the package | Windows 10 or 11 itself |
| All packages installed | Automatic installation of Python and FFmpeg (`winget`) |
| 18 audio files and the PDF recognised | The `.bat` files, shortcuts, hidden window |
| Audio clips produced, typo rejected, exact answer accepted | Windows stopping the process |
| Stop, start, same position | SmartScreen and antivirus reactions |
| Backup, restore, damaged backup refused, uninstall | |
| 94 automated tests | |

An update over an existing installation kept the progress in an earlier run; it was not repeated with the last small changes. Loading the speech model for a new book was also tested only in that earlier run.

## Not tested

Windows itself, macOS, Docker, Safari, Firefox, screen readers, real phones or tablets, and uploading all 18 full files through the browser.
