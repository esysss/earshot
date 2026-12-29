# Install Earshot on Windows

> **Status: not tested on Windows.** The installer and scripts were run on Linux with the Windows builds of Python and FFmpeg inside a compatibility layer (Wine). See [Final test report](TEST_RESULTS.md) for exactly what that covered. Treat your first installation as the real test, and keep your original files where they are.

## What you need

| Item | Version | Where from |
|---|---|---|
| Windows | 10 or 11, 64-bit Intel/AMD | |
| Python | 3.12, 3.13 or 3.14, 64-bit | the installer offers it through `winget`, or [python.org](https://www.python.org/downloads/windows/) |
| FFmpeg | any recent version, with `ffmpeg.exe` and `ffprobe.exe` | the installer offers it through `winget` (`Gyan.FFmpeg`), or [gyan.dev](https://www.gyan.dev/ffmpeg/builds/) |
| A book as PDF and its audiobook | English | your own copies; none are included |
| Internet | for the installation | and once more when you import your first book |
| Disk space | about 1 GB for the program and packages | plus about 1.2 GB for speech models |

Optional: [Tesseract](https://github.com/UB-Mannheim/tesseract/wiki), only for scanned PDFs. Node.js is not needed. Administrator rights are not needed for Earshot; Windows may ask for them for FFmpeg or Python.

ARM computers (Snapdragon) need the 64-bit Intel/AMD Python, and this is untested.

## Install

1. Download the ZIP from GitHub (**Code**, **Download ZIP**), right-click it, **Extract all**, and open the extracted folder. Do not start it from inside the ZIP.
2. Double-click **Install Earshot.bat**. If Windows shows "Windows protected your PC", that is because the file is not signed: **More info**, **Run anyway**.
3. Answer yes if it offers to install Python or FFmpeg.
4. When asked for a folder with your PDF and audiobook, press Enter to skip. That question is for moving an existing Earshot to a new computer.
5. The browser opens at `http://127.0.0.1:8765`. From now on use the **Earshot** shortcut on the desktop.
6. Choose **Library**, **Add a book**, and drop your PDF and all its audio files together. The first import downloads the speech models, and a long audiobook takes hours.

Installation goes to `%LOCALAPPDATA%\Earshot`:

| Folder | Content |
|---|---|
| `app` | program, replaced by updates |
| `venv` | Python packages |
| `data` | database, transcripts, `backups`. **Your progress is here** |

You can delete the extracted folder afterwards, but keep the ZIP file. The scripts for daily use are in the extracted folder; the same scripts are in `app\windows`.

## Daily use

| File | What it does |
|---|---|
| Desktop shortcut or `Start Earshot.bat` | starts Earshot in the background and opens the browser |
| `Stop Earshot.bat` | stops it. Closing the browser is always safe; stopping is only needed before moving data |
| `Find my audiobook files.bat` | after you move the audio files |
| `Back up my progress.bat` | saves a checked copy in `Documents\Earshot backups` |
| `Restore a backup.bat` | checks and restores a backup |
| `Uninstall Earshot.bat` | removes the program and keeps `data` |

Only this computer can open the address; other devices on your network cannot.

## Update

Extract the new ZIP and run its **Install Earshot.bat**. Your `data` folder is kept, and a backup is made first.

## If something goes wrong

- **Python was not found**: install it from python.org, then run the installer again. The "python" that opens the Microsoft Store is not enough.
- **FFmpeg was not found**: unpack an FFmpeg build, then run in PowerShell, from the extracted folder:
  `powershell -ExecutionPolicy Bypass -File windows\install.ps1 -FfmpegDir "C:\path\to\ffmpeg\bin"`
- **A package cannot be loaded (DLL error)**: install the [Microsoft Visual C++ Redistributable, x64](https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist) and start again.
- **Port in use**: `setx EARSHOT_PORT 8770`, open a new window, start again.
- **No sound or "file is missing"**: run `Find my audiobook files.bat`.
- **Anything else**: the log is `%LOCALAPPDATA%\Earshot\earshot.log.err`.

## First check on your computer

Do this after adding a book. It takes five minutes:

1. Open a chapter; the first sentence plays by itself.
2. Type a mistake; it is marked. Correct it; the next sentence plays.
3. Run `Stop Earshot.bat`, start again, press **Continue**; you are at the same sentence.
4. Settings, **Download backup**, then **Choose backup** with that file; the preview shows your numbers.
5. Settings shows no message about missing files.
