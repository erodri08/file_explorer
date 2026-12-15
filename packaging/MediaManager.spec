# PyInstaller spec for building "Media Manager.app".
# Build with:  ./packaging/build_macos.sh   (or: pyinstaller packaging/MediaManager.spec)

import os
from PyInstaller.utils.hooks import collect_submodules

from media_manager import APP_NAME, __version__

HERE = os.path.abspath(SPECPATH)
ICON = os.path.join(HERE, "AppIcon.icns")

a = Analysis(
    [os.path.join(HERE, "entry.py")],
    pathex=[os.path.dirname(HERE)],
    hiddenimports=collect_submodules("media_manager") + [
        "pillow_heif", "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets",
    ],
    excludes=["tkinter", "pytest", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
              "PySide6.QtQuick", "PySide6.QtQml", "PySide6.Qt3DCore", "PySide6.QtCharts",
              "PySide6.QtDataVisualization", "PySide6.QtPdf"],
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP_NAME,
    console=False,
    argv_emulation=False,
)

coll = COLLECT(exe, a.binaries, a.datas, name=APP_NAME)

app = BUNDLE(
    coll,
    name=f"{APP_NAME}.app",
    icon=ICON if os.path.exists(ICON) else None,
    bundle_identifier="com.mediamanager.app",
    version=__version__,
    info_plist={
        "CFBundleDisplayName": APP_NAME,
        "CFBundleShortVersionString": __version__,
        "NSHighResolutionCapable": True,
        "NSRequiresAquaSystemAppearance": False,  # follow light/dark mode
        "LSMinimumSystemVersion": "12.0",
        "LSApplicationCategoryType": "public.app-category.productivity",
        # Lets you drop folders/files onto the Dock icon to open them.
        "CFBundleDocumentTypes": [{
            "CFBundleTypeName": "Folders and Files",
            "CFBundleTypeRole": "Viewer",
            "LSHandlerRank": "Alternate",
            "LSItemContentTypes": ["public.folder", "public.item"],
        }],
    },
)
