# Track Organize

A small Windows tool that sorts the MP3s on a flash drive (or any folder) into **artist folders** — using only the file names (and ID3 tags when present).

No installation of packages: pure Python + tkinter.

## Preview
![Main window](docs/screenshot-main.png)

| Persian UI | Edit with suggestions |
|---|---|
| ![Persian](docs/screenshot-persian.png) | ![Edit](docs/screenshot-edit.png) |

*Previews are rendered from the app's real results on a demo library; the Windows window may look slightly different.*

## Features
- Works out which part of the name is the **artist** and which is the **title**, whatever the naming style:
  `Artist - Title`, `Title - Artist`, `1_4 - Title - Artist (320)`, underscores, site tags, `feat.` / `&` / `x` credits, multi-word artists.
- Learns from **your library**: existing artist folders, how often a name repeats, and the order each source uses.
- Adds files to **existing folders**, creates new ones, and recognises partial names (`Shad` → folder `Shad Name`).
- Featured artists are credited; when several have folders, the better-known one gets the file.
- Strips **promo/spam tags** glued to names (site names, `@channel` ids, `(Download from …)`, URLs) — also from ID3 tags — without touching real titles.
- Optional rename to `Artist - Title` (the title is never dropped).
- **Preview before moving**, multi-select rows, bulk edit, artist suggestions while typing, copy any text.
- **Undo** the last run; optional `.m3u` playlist.
- Dark minimal UI, English / Persian (فارسی) toggle.

## How to use
1. Click **Choose folder** and pick your music folder (or flash drive).
2. Check the preview table. Rows marked **guess** deserve a look; double-click a row to fix the artist.
   Select several rows (Ctrl/Shift+click) to move them together.
3. Choose the **Options** you want (each one explains itself).
4. Click **Start**. Changed your mind? **Undo** puts everything back.

## Run
```
python track_organize.py
```
Requires Python 3.8+ (tkinter is included in the official Windows installer).

## Download the .exe
Push a tag (`git tag v1.0 && git push --tags`) and GitHub Actions builds `TrackOrganize.exe` and attaches it to the release. Or run `build_exe.bat` on Windows.

## Build an .exe by hand
```
pip install pyinstaller
pyinstaller --onefile --windowed --name TrackOrganize track_organize.py
```

## Tests
```
python -m unittest discover -s tests
```

## How it decides (short)
1. ID3 tags, if present and sensible.
2. Existing folders and repeated names across the whole library.
3. Per-source naming order learned from the files themselves.
4. If still unsure, the row is marked **guess** or goes to `_Unsorted` — you can fix it in the preview.

## About
**Track Organize** is made by **Parsa (Parswz)** — an independent music producer and developer.
Built because sorting thousands of MP3s by hand is no fun.

Found a file name it gets wrong? Open an issue and paste the file name — it will be added to the tests.

## License
MIT © 2026 Parswz
