# Backup, restore, and moving to another computer

## What is stored where

| What | Where | In a backup |
|---|---|---|
| Book text, chapters, timestamps, reviews, answers, difficult words, settings, position | `data/earshot.db` | yes |
| Transcripts used to match again | `data/cache/asr` | no, only needed for corrections; can be made again |
| Speech models | `data/models` | no, downloaded again when needed |
| Your PDF and audio files | wherever you keep them | no, back them up yourself |

Books added through the browser are the exception: their files are copied to `data/uploads`. Copy that folder too.

A backup contains the full text of the book. Keep it as private as the book.

## Back up

- **In the app:** Settings, **Download backup**.
- **Windows:** `Back up my progress.bat`. For a USB drive: `powershell -ExecutionPolicy Bypass -File windows\backup.ps1 -To E:\`
- **Command line:** from `backend`, `python -m app.cli backup [file.db]`

Every backup is made with SQLite's own backup function, so it is safe while Earshot runs, and is then opened and checked. Do not copy `earshot.db` by hand while Earshot runs: recent answers may still be in the `-wal` file beside it.

Earshot also makes a copy by itself on each day of use (seven are kept) and before every database update, in `data/backups`. These are on the same disk, so they do not protect against a lost computer.

## Restore

- **In the app:** Settings, **Choose backup**. You see what it contains before you confirm.
- **Windows:** `Restore a backup.bat`
- **Command line:** `python -m app.cli restore file.db`

A damaged file, a file from another program, or one from a newer Earshot is refused and nothing changes. The current state is saved to `data/backups` before it is replaced, so a restore can be undone. The locations of your audio files on this computer are kept.

To check a file without restoring: `python -m app.cli check file.db`

## Move to another computer

1. Old computer: make a backup and copy it, your PDF and your audio files to a drive.
2. New computer: install Earshot from the package ([Windows guide](WINDOWS.md)) and give it the folder with the audio files.
3. Restore the backup. If you added books through the browser, stop Earshot and also copy `data/uploads`.
4. Run **Find my audiobook files** with the folder (`python -m app.cli relink folder` elsewhere). Files are recognised by contents (SHA-256), so drive letters and names may change. An edited or converted copy is a different file and is not recognised.
5. Settings must show no missing files. Press **Continue**: you are where you left off.

Do not use both computers in parallel: two sets of progress cannot be merged.
