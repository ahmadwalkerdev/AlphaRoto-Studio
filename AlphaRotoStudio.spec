# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec AlphaRoto Studio: ONEDIR gabungan, windowed.

Satu payload aplikasi Windows:

    dist/AlphaRotoStudio/
    ├── AlphaRotoStudio.exe   (aplikasi utama)
    ├── AlphaMovPlayer.exe    (player tes alpha)
    └── _internal/            (Python, PySide6/Qt, OpenCV, ONNX Runtime,
                               FFmpeg, dan DLL native lain; dipakai bersama)

Dua Analysis digabung dengan MERGE lalu satu COLLECT, sehingga kedua exe
berbagi folder _internal yang sama. Ini jalur utama sejak v1.3.0 mengikuti
pola installer Sky: payload onedir dibungkus NSIS menjadi Setup.exe yang
sekali instal langsung terpasang, bukan onefile/portable.

Build:  pyinstaller --clean AlphaRotoStudio.spec   (atau build_windows.bat)
Freeze wajib di Windows/CI Windows agar DLL Python/Qt/CUDA cocok dengan PC
pengguna; spec ini tidak mengubah binary Linux menjadi payload Windows.
"""
from pathlib import Path

datas, binaries, hiddenimports = [], [], []

# FFmpeg bawaan imageio-ffmpeg (ffmpeg.exe) ikut ke payload onedir.
try:
    import imageio_ffmpeg

    ffmpeg_exe = Path(imageio_ffmpeg.get_ffmpeg_exe())
    binaries.append((str(ffmpeg_exe), "imageio_ffmpeg/binaries"))
except Exception as exc:  # build tetap jalan; aplikasi fallback ke PATH
    print(f"PERINGATAN spec: imageio-ffmpeg tidak ditemukan ({exc})")

# ONNX Runtime: DLL provider CUDA/CPU harus ikut terbawa.
try:
    from PyInstaller.utils.hooks import collect_all, collect_dynamic_libs

    ort_datas, ort_binaries, ort_hidden = collect_all("onnxruntime")
    datas += ort_datas
    binaries += ort_binaries
    hiddenimports += ort_hidden
    binaries += collect_dynamic_libs("cv2")
except Exception as exc:
    print(f"PERINGATAN spec: onnxruntime/cv2 tidak lengkap ({exc})")

main_analysis = Analysis(
    ["run.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib"],
    noarchive=False,
)

# Player tidak mengimpor OpenCV/ONNX di kodenya sendiri. Binary gabungan di
# _internal tetap tersedia untuk aplikasi utama; exe player hanya memakai
# modul pada PYZ-nya sendiri.
player_analysis = Analysis(
    ["run_player.py"],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=["PySide6.QtMultimedia"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "cv2", "onnxruntime"],
    noarchive=False,
)

# Multipackage: dependensi bersama tidak diduplikasi, lalu satu COLLECT di
# bawah menaruh kedua exe dalam satu folder payload yang sama.
MERGE(
    (main_analysis, "run", "AlphaRotoStudio"),
    (player_analysis, "run_player", "AlphaMovPlayer"),
)

main_pyz = PYZ(main_analysis.pure)
player_pyz = PYZ(player_analysis.pure)

main_exe = EXE(
    main_pyz,
    main_analysis.scripts,
    [],
    exclude_binaries=True,  # onedir: binary masuk _internal lewat COLLECT
    name="AlphaRotoStudio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # UPX bisa merusak DLL CUDA/ONNX; sengaja dimatikan
    console=False,  # windowed, tanpa jendela konsol
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

player_exe = EXE(
    player_pyz,
    player_analysis.scripts,
    [],
    exclude_binaries=True,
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
    main_exe,
    player_exe,
    main_analysis.binaries,
    main_analysis.datas,
    player_analysis.binaries,
    player_analysis.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="AlphaRotoStudio",
)
