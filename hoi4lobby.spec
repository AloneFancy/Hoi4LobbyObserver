# -*- mode: python ; coding: utf-8 -*-
import os
from pathlib import Path

project_root = Path(SPECPATH)
target_arch = os.environ.get("HOI4LOBBY_TARGET_ARCH")

a = Analysis(
    [str(project_root / "src" / "hoi4lobby" / "app.py")],
    pathex=[str(project_root / "src")],
    binaries=[],
    datas=[
        (str(project_root / "src" / "hoi4lobby" / "static" / "index.html"), "static"),
        (str(project_root / "src" / "hoi4lobby" / "static" / "dashboard.css"), "static"),
        (str(project_root / "src" / "hoi4lobby" / "static" / "dashboard.js"), "static"),
        (str(project_root / "src" / "hoi4lobby" / "static" / "assets" / "undead_cowboy_favicon.ico"), "static/assets"),
        (str(project_root / "src" / "hoi4lobby" / "static" / "assets" / "undead_cowboy_logo.png"), "static/assets"),
    ],
    hiddenimports=[
        "hoi4lobby.app",
        "hoi4lobby.parser",
        "hoi4lobby.steam_client",
        "hoi4lobby.steam_game",
        "hoi4lobby.web_auth",
        "hoi4lobby.web_server",
    ],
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
    [],
    exclude_binaries=True,
    name="hoi4lobby",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    target_arch=target_arch,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="hoi4lobby",
)
