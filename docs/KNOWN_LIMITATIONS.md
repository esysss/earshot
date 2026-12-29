# Known limitations

## Matching and narration
- **Verified match** normally means that automatic checks found no difference, not that a person listened. Speech recognition can miss a change by the narrator. "Approved by you" is shown separately.
- **Narration differs** is set automatically only when two different speech models hear the same words at the same place. They can still share a mistake. You can correct every decision in the review screen.
- The narration transcript is machine-made and can contain mistakes, above all in names. It is never used as the spelling.
- Small differences that a listener could not tell apart in spelling are ignored on purpose: "nonetheless" and "none the less", numbers as words, sound-alikes, British and American forms.
- Sentence times come from word times and pauses, not from a phoneme aligner. Without a pause between sentences, a clip can include or lose a fraction of a second.
- Two speech models checked the clip edges. A few clips can still begin or end too close; correct them with **Audio cut in the wrong place?**
- Sentences that are missing from the recording are left out of practice.

## Answers
- In **Spelling**, capitals, punctuation and accents are ignored unless switched on. A real word that is wrong in context ("their" for "there") is a mistake; there is no list of tolerated misspellings.
- If you write the narrator's word where the page differs, nothing is counted against you, but the printed word is still required.

## Use
- One learner per installation. Two computers cannot be synchronised.
- Speech models are English only. Definitions are missing for some names and rare words.
- Access from other devices is off on Windows. If you enable it elsewhere, set an access code; there is no encryption without a proxy.
- The Windows installer is not signed, so Windows shows a warning.
- A new book of this length takes hours to transcribe on an ordinary processor.

## Not tested
Windows itself, macOS, Docker, Safari, Firefox, real phones or tablets, screen readers, and uploading a full-length audiobook through the browser.
