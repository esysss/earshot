# How processing works

1. **Files.** `ffprobe` reads codec, length, track tags and embedded chapter markers. The SHA-256 of each file detects repeated uploads and keys the cache.
2. **PDF.** Text is read from the text layer with font sizes and positions. Chapters come from the PDF outline, or from large headings when there is none. Page numbers, repeated headers, watermarks, footnotes and ornaments are left out and listed in the import details. Pages without text are read with Tesseract OCR and flagged for checking. Sentences are split by rules that know abbreviations, quotations, verse and dialogue. `original_text` is never changed; a manual correction is stored beside it.
3. **Speech.** NVIDIA Parakeet TDT 0.6b v2 (int8, through sherpa-onnx) runs on the CPU. Audio is cut only at quiet points into pieces of 16 to 30 s. The result is a list of words with times. It is used only to find where the PDF text is spoken and is never shown as spelling.
4. **Matching.** Both texts become word streams; the audio stream spans all files, so file borders do not matter. Five-word sequences that occur exactly once on each side become anchors, and only a consistent increasing chain is kept. Dynamic programming with fuzzy comparison fills the gaps.
5. **Edges.** The start and end of each sentence move into the surrounding pause, found on a 10 ms loudness curve. If a printed word is spoken in two parts ("none the less") and the clip would cut it, the edge moves, but only when the neighbouring spoken words complete the printed word exactly.
6. **Confidence.** Share of PDF words heard, reduced for extra spoken words, a missing first or last word, or an impossible speaking rate.

| Confidence | Status | In practice |
|---|---|---|
| 0.80 and above | Matched | yes |
| 0.35 to 0.80 | Check | yes, with 1.5 s extra on each side |
| below 0.35 | No audio | no, until timed by hand |
| set by the user | Set by you | yes, and kept when matching again |

7. **Wording.** The words heard for each sentence are compared with the printed ones. Where they differ, a second, unrelated model (Whisper small.en) listens to that clip without being told the printed text.

| Status | When |
|---|---|
| Verified match | no difference, or one of the two models hears the printed words |
| Narration differs from printed text | both models hear the same different words at the same place |
| Requires manual review | the models disagree, the position is uncertain, or there is no audio |

When a word seems to be missing at the start or end of a clip, the second model also hears three seconds on each side. If the printed words are there, the sentence goes to review instead of being called different.

Decisions you make are never overwritten.

8. **Virtual audiobook.** Each chapter is stored as an ordered list of (file, start, end). Clips are cut on demand as MP3 and cached. Originals are never written to.
9. **Checks.** Number and order of files by name, by track tag and, independently, by spoken text; order of chapters; repeated narration; PDF passages without audio; audio without PDF text.

Imports run in a separate process from a queue in the database. They retry, survive a restart, and reuse finished transcripts.

## Limits
- Times come from recogniser word times plus pauses, not from a phoneme-level forced aligner. Where the narrator leaves no pause between sentences, a cut can clip or include a fraction of a second.
- The speech model is English only.
- `original_text` for scanned PDFs is OCR output and can contain errors.
- Dictionary data covers common American English forms (British spellings are looked up through their American form). Some names and rare forms have no entry.

## External services, cost and privacy
None are used while importing or practising. These are downloaded once, and nothing of yours is sent:

| Item | From | Licence |
|---|---|---|
| Parakeet TDT 0.6b v2 | Hugging Face | CC BY 4.0 (NVIDIA) |
| Whisper small.en | Hugging Face | MIT |
| WordNet | NLTK data | WordNet licence |
| CMU Pronouncing Dictionary | PyPI | BSD style |

A paid cloud transcription service could replace `pipeline/asr.py` (it must return `[word, start, end]`) and would be faster, but the whole audiobook would have to be sent to that company. It is not needed.
