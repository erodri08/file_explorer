# PyInstaller spec for building "Media Manager.app".
# Build with:  ./packaging/build_macos.sh   (or: pyinstaller packaging/MediaManager.spec)

import os
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

from media_manager import APP_NAME, __version__

HERE = os.path.abspath(SPECPATH)
ICON = os.path.join(HERE, "AppIcon.icns")

a = Analysis(
    [os.path.join(HERE, "entry.py")],
    pathex=[os.path.dirname(HERE)],
    datas=collect_data_files("customtkinter") + collect_data_files("docx") + collect_data_files("pptx"),
    hiddenimports=collect_submodules("media_manager") + ["pillow_heif"],
    excludes=["pytest"],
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
        "LSMinimumSystemVersion": "11.0",
    },
)
