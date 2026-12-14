# Media Manager

A macOS app for browsing files and editing metadata.

### Supported Files

* **Photos:** JPG, TIFF, PNG, BMP, HEIC, WEBP
* **Videos:** MP4, MOV, MKV, AVI
* **Audio:** MP3, WAV, FLAC, OGG, M4A
* **Documents:** PDF, DOCX, XLSX, PPTX

Features include metadata editing, cover art, image conversion, file renaming, date editing, sorting, and previews.

## Install the App

You need a Python with Tk 8.6+ (only to build the app, not to run it):

```bash
brew install python-tk
```

Build **Media Manager.app**:

```bash
./packaging/build_macos.sh
```

The app appears at `dist/Media Manager.app`. Double-click it to open, or drag it into **Applications**.
To build it and move it into `/Applications` in one step (no copy is left in `dist`):

```bash
./packaging/build_macos.sh --install
```

The app is self-contained: Python and all libraries are bundled inside it.

### Optional tools

These are found automatically (in `/opt/homebrew/bin` or `/usr/local/bin`) when the app runs:

```bash
brew install ffmpeg    # video metadata and thumbnails
brew install poppler   # PDF thumbnails
xcode-select --install # SetFile, for changing the macOS "Created" date
```

## Development

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m media_manager   # run from source
.venv/bin/pytest                    # run tests
```

### Project layout

```
media_manager/
  app.py              entry point (main)
  config.py           file-type groups, external tool paths
  utils.py            file kind, sizes, filesystem dates
  imaging.py          image conversion, list thumbnails
  handlers/           one metadata handler per file type
    base.py           BaseHandler interface + fallback
    images.py         EXIF (JPEG/TIFF), PNG, other images
    video.py          ffmpeg-backed video tags
    audio.py          MP3/WAV/FLAC/OGG/M4A tags + cover art
    documents.py      PDF, Word, Excel, PowerPoint
  ui/
    main_window.py    toolbar, sortable file list, thumbnails
    detail_panel.py   preview + editor panel
packaging/            PyInstaller spec, icon, macOS build script
tests/                pytest suite
```

## Usage

1. Choose a folder and select a file.
2. Edit the available metadata, filename, or date.
3. Use **Convert Format** for images or **Change Cover Art** for audio.
4. Click **Save Changes**.

## Notes

* Image conversion creates a new file and keeps the original.
* Video metadata editing requires ffmpeg.
* PNG/BMP/WEBP do not support embedded EXIF dates.
* DOCX/XLSX/PPTX files must be closed before saving.
