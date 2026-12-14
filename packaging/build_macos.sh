#!/bin/bash
# Builds "dist/Media Manager.app", a standalone Mac app you can double-click.
#
# Usage:  ./packaging/build_macos.sh            # build only
#         ./packaging/build_macos.sh --install  # build and copy to /Applications
set -euo pipefail

cd "$(dirname "$0")/.."
APP_NAME="Media Manager"
VENV=".venv"

# Pick a Python whose Tk is 8.6+ (macOS's built-in Python shows a blank window).
find_python() {
    for candidate in python3.14 python3.13 python3.12 python3.11 python3 \
                     /opt/homebrew/bin/python3 /usr/local/bin/python3; do
        if command -v "$candidate" >/dev/null 2>&1 &&
           "$candidate" -c 'import sys, tkinter; sys.exit(0 if tkinter.TkVersion >= 8.6 else 1)' 2>/dev/null; then
            command -v "$candidate"
            return 0
        fi
    done
    return 1
}

if [ ! -x "$VENV/bin/python" ] ||
   ! "$VENV/bin/python" -c 'import sys, tkinter; sys.exit(0 if tkinter.TkVersion >= 8.6 else 1)' 2>/dev/null; then
    PYTHON=$(find_python) || {
        echo "No Python with Tk 8.6+ found. Install one with:  brew install python-tk" >&2
        exit 1
    }
    echo "Creating virtual environment with $PYTHON"
    rm -rf "$VENV"
    "$PYTHON" -m venv "$VENV"
fi

echo "Installing dependencies..."
"$VENV/bin/python" -m pip install --quiet --upgrade pip
"$VENV/bin/python" -m pip install --quiet -e ".[dev]"

echo "Drawing app icon..."
"$VENV/bin/python" packaging/make_icon.py

echo "Building $APP_NAME.app..."
"$VENV/bin/pyinstaller" --noconfirm --clean \
    --distpath dist --workpath build packaging/MediaManager.spec

APP_PATH="dist/$APP_NAME.app"
echo ""
echo "Built: $APP_PATH"

if [ "${1:-}" = "--install" ]; then
    # Move (not copy) so only one copy of the app exists on the Mac.
    rm -rf "/Applications/$APP_NAME.app"
    mv "$APP_PATH" /Applications/
    rm -rf dist build
    echo "Installed to /Applications/$APP_NAME.app (build files cleaned up)"
else
    echo "Double-click it in Finder, or drag it into your Applications folder."
fi
