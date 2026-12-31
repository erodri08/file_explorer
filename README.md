# Media Manager

A Finder-style Mac app for browsing files and editing their metadata, with a
built-in video and audio player.

### Supported Files

* **Photos:** JPG, TIFF, PNG, HEIC, WEBP, BMP, GIF
* **Videos:** MP4, MOV, M4V, MKV, AVI
* **Audio:** MP3, M4A, WAV, AIFF, FLAC, OGG, Opus
* **Documents:** PDF, DOCX, XLSX, PPTX
* **Any file:** Finder tags and Created/Modified dates

### Features

* **File-explorer window**: a folder tree on the left (your Home folder and every
  drive, expandable like Windows File Explorer, and it follows the open folder),
  Icons / List / Columns views, back, forward and up, path bar, status bar, folder filter,
  Quick Look (Space).
* **Mini player** for videos and audio in the inspector: seek, volume, speed, full screen.
* **Edit metadata**:
  * **Photos:** title, description, keywords, rating, photographer, camera, lens, GPS.
  * **Audio:** title, artist, album, track/disc, BPM, lyrics, label, ISRC and cover art.
  * **Several audio files at once:** select them (⌘-click, ⇧-click or ⌘A) to change artist, album artist,
    album, year, genre, disc, composer, label, comment, cover art and more for all of them. Fields that
    differ show "Multiple values" and stay as they are unless you type something or press ✕ to clear them.
  * **Reset Cover for Spotify…** (Cover Art section, one or several songs): for covers that show in this
    app but are blank in Spotify. Re-embeds the cover as a plain square JPEG (up to 1000 px) marked as the
    front cover, and removes old or duplicate cover data. The audio isn't touched.
  * **Videos:** title, artist, show/season/episode, description, location and more.
  * **PDF and Office:** title, author, company, manager, keywords, status and more.
  * The inspector also shows read-only details such as dimensions, duration, codecs, pages and exposure.
* **Dates**: separate labelled boxes for Year, Month, Day, Hour, Minute and Second.
  Choose whether to apply the date to the date inside the file (Date Taken, Recorded,
  Document Created), the Finder Created date, the Modified date, or any combination.
* **File operations**: rename, duplicate, new folder, Move to Trash (⌘⌫),
  Delete Immediately (⌥⌘⌫), convert image formats.
* **Live updates**: changes made in other apps show up within a few seconds in the file list, the
  inspector and the folder tree. Edits you haven't saved are never overwritten.
* **Customizable** (Media Manager ▸ Settings, ⌘,): light/dark mode, accent colour,
  text size, icon size, default view, inspector sections, hidden files, thumbnails,
  Trash confirmation.

## Install the App

You need Python 3.11+ to build the app (`brew install python`). Then run:

```bash
./packaging/build_macos.sh --install
```

This moves **Media Manager.app** into Applications. Open it from Spotlight,
Launchpad or the Applications folder. Python and Qt are bundled inside the app.
Run the command again after any code change to update it.

### Optional tools

```bash
brew install ffmpeg   # editing video metadata (playback works without it)
```

## Keyboard Shortcuts

| Action | Keys | Action | Keys |
|---|---|---|---|
| Icons / List / Columns | ⌘1 / ⌘2 / ⌘3 | Quick Look | Space |
| Back / Forward | ⌘[ / ⌘] | Open | ⌘O or ⌘↓ |
| Enclosing folder | ⌘↑ | Rename | Return |
| Go to folder | ⇧⌘G | Duplicate | ⌘D |
| Filter folder | ⌘F | New folder | ⇧⌘N |
| Save changes | ⌘S | Move to Trash | ⌘⌫ |
| Show/hide folder tree | ⌃⌘S | Show/hide inspector | ⇧⌘P |
| Bigger / smaller icons | ⌘= / ⌘- | Show hidden files | ⇧⌘. |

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
  app.py              entry point
  settings.py         user preferences (QSettings)
  editing.py          save pipeline: rename, metadata, tags, dates, trash
  batch.py            shared tags of several audio files: read and apply
  macos.py            Finder tags, Created date, Quick Look, Show in Finder
  imaging.py          image format conversion
  config.py, utils.py file types, tool paths, helpers
  handlers/           one metadata handler per file type
    images.py         JPEG/TIFF/PNG EXIF + PNG text; previews for others
    video.py          ffprobe/ffmpeg container tags
    audio.py          ID3 / Vorbis / MP4 tags and cover art (mutagen)
    documents.py      PDF (pypdf) and Office (edits docProps only)
  ui/
    main_window.py    toolbar, views, menus, file actions
    file_model.py     background folder listing + Kind/Size columns
    thumbnails.py     threaded thumbnail cache (Quick Look for docs/video)
    live.py           picks up changes made by other apps
    sidebar.py        folder tree (Home + drives, loads as you expand)
    inspector.py      preview, player, editors, Save/Revert/Trash
    batch_field.py    one tag editor for several files
    media_player.py   mini video/audio player
    date_editor.py    labelled date/time fields
    preferences.py    Settings window
    theme.py          appearance, accent colour, stylesheet
packaging/            PyInstaller spec, icon, macOS build script
tests/                pytest suite
```

## Notes

* Photo and document metadata is edited without re-compressing anything. Office files only have their
  properties part rewritten.
* Saving keeps a file's Finder Created date and tags, even when the file has to be rewritten.
* HEIC, WEBP and BMP photos can't store editable metadata without re-compressing them. Convert to JPEG to edit them fully.
* Close Office documents before saving changes to them.
