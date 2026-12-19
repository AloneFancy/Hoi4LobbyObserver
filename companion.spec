# -*- mode: python ; coding: utf-8 -*-
import os
from pathlib import Path

project_root = Path(SPECPATH)
target_arch = os.environ.get("HOI4LOBBY_TARGET_ARCH")

a = Analysis(
    [str(project_root / "companion.py")],
    pathex=[str(project_root)],
    binaries=[],
    datas=[],
    hiddenimports=["companion", "parser", "steam_client"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="hoi4lobby-companion",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    target_arch=target_arch,
)
