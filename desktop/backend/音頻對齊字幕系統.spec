# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

from pathlib import Path

backend = Path(SPECPATH)
datas, binaries, hiddenimports = collect_all("aeneas")
datas.append((str(backend.parent / "frontend/dist"), "frontend_dist"))
nltk_data = backend / "nltk_data"
if nltk_data.is_dir():
    datas.append((str(nltk_data), "nltk_data"))


a = Analysis(
    [str(backend / "gui.py")],
    pathex=[str(backend.parent.parent)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='音頻對齊字幕系統',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='音頻對齊字幕系統',
)
app = BUNDLE(
    coll,
    name='音頻對齊字幕系統.app',
    icon=None,
    bundle_identifier=None,
)
