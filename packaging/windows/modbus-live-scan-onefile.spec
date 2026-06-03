# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

ROOT = Path(SPECPATH).parents[1]
ENTRYPOINT = "src/modbus_live_scan/app/__main__.py"
MIGRATIONS_SQL = "src/modbus_live_scan/storage/migrations/*.sql"
RX_ONLY_GUIDE = "docs/hardware/rx-only-wiring-guide.md"

datas = [
    (str(ROOT / MIGRATIONS_SQL), "modbus_live_scan/storage/migrations"),
    (str(ROOT / RX_ONLY_GUIDE), "docs/hardware"),
]

a = Analysis(
    [str(ROOT / ENTRYPOINT)],
    pathex=[str(ROOT / "src")],
    binaries=[],
    datas=datas,
    hiddenimports=[],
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
    a.zipfiles,
    a.datas,
    [],
    name="modbus-live-scan-onefile",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
)
