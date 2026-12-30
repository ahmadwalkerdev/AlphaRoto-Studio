# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec Alpha MOV Player mandiri: ONEDIR, windowed, ringan.

Jalur utama rilis adalah AlphaRotoStudio.spec, yang menaruh
AlphaMovPlayer.exe di payload onedir yang sama dengan aplikasi utama
(dist/AlphaRotoStudio/). Spec ini hanya untuk kebutuhan opsional membangun
player saja tanpa OpenCV/ONNX Runtime:

    dist/AlphaMovPlayer/
    ├── AlphaMovPlayer.exe
    └── _internal/

Build opsional: pyinstaller --clean AlphaMovPlayer.spec
"""
from pathlib import Path

binaries = []
try:
    import imageio_ffmpeg

    ffmpeg_exe = Path(imageio_ffmpeg.get_ffmpeg_exe())
    binaries.append((str(ffmpeg_exe), "imageio_ffmpeg/binaries"))
except Exception as exc:
    print(f"PERINGATAN spec player: imageio-ffmpeg tidak ditemukan ({exc})")

a = Analysis(
    ["run_player.py"],
    pathex=[],
    binaries=binaries,
    datas=[],
    hiddenimports=["PySide6.QtMultimedia"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "cv2", "onnxruntime"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,  # onedir, bukan onefile
    name="AlphaMovPlayer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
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
    upx=False,
    upx_exclude=[],
    name="AlphaMovPlayer",
)
