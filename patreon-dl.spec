# -*- mode: python ; coding: utf-8 -*-
"""Spec de PyInstaller para un binario Linux standalone (one-file).

Uso:
    pyinstaller patreon-dl.spec

Genera ``dist/patreon-dl``. Requiere que ``ffmpeg`` esté en el PATH del
sistema destino — no se bundlea.
"""

from PyInstaller.utils.hooks import collect_submodules

# yt-dlp tiene ~1200 extractores cargados dinámicamente;
# PyInstaller no los detecta por análisis estático.
hiddenimports = collect_submodules("yt_dlp")

a = Analysis(
    ["src/patreon_dl/__main__.py"],
    pathex=["src"],
    binaries=[],
    datas=[],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "matplotlib",
        "numpy",
        "pandas",
        "PIL",
        "pytest",
        "mypy",
        "ruff",
        "vcrpy",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="patreon-dl",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
