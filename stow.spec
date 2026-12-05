from __future__ import annotations

import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files

ROOT = Path(os.getcwd())
BUNDLED_FFMPEG = os.environ.get("STOW_BUNDLED_FFMPEG", "")

datas, binaries, hiddenimports = collect_all("yt_dlp")
datas += collect_data_files("stow")
hiddenimports += ["stow.desktop"]

if BUNDLED_FFMPEG and Path(BUNDLED_FFMPEG).is_file():
    binaries.append((BUNDLED_FFMPEG, "."))

a = Analysis(
    [str(ROOT / "src" / "stow" / "desktop.py")],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "playwright", "mypy", "ruff"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Stow",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=sys.platform != "win32",
)

if sys.platform == "darwin":
    app = BUNDLE(
        exe,
        name="Stow.app",
        icon=None,
        bundle_identifier="com.stow.video",
        info_plist={
            "CFBundleDisplayName": "Stow",
            "CFBundleShortVersionString": "0.2.0",
            "NSHighResolutionCapable": True,
        },
    )
