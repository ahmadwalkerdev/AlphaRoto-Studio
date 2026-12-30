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
import sysconfig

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

    # Paket nvidia-*-cu12 tidak diimpor sebagai modul Python oleh aplikasi,
    # jadi PyInstaller tidak otomatis membawa DLL-nya. Allowlist eksplisit
    # di bawah adalah dependensi PE onnxruntime_providers_cuda.dll
    # (cudart/cuBLAS/cuBLASLt/cuFFT/cuDNN) plus sublibrary cuDNN untuk
    # conv/pooling/graph RVM dan NVRTC untuk engines runtime-compiled.
    # JANGAN glob semua nvidia/*/bin/*.dll: itu ikut membawa cudnn_adv
    # (RNN/CTC/attention, tidak dipakai RVM), duplikat nvrtc .alt, dan
    # cuRAND sehingga payload membengkak >1,9 GB dan makensis 32-bit
    # gagal memory-map. DLL ditaruh di onnxruntime/capi, folder yang sama
    # dengan onnxruntime_providers_cuda.dll. Lisensi paket yang DLL-nya
    # benar-benar ikut payload disertakan.
    NVIDIA_DLL_ALLOWLIST = (
        "cudart64_12.dll",
        "cublas64_12.dll",
        "cublasLt64_12.dll",
        "cufft64_11.dll",
        "nvJitLink_120_0.dll",
        "nvrtc64_120_0.dll",
        # Nama builtins mengikuti minor CUDA (mis. ...64_129.dll untuk
        # 12.9); pola satu file ini ditangani khusus di bawah.
        "nvrtc-builtins64_*.dll",
        "cudnn64_9.dll",
        "cudnn_cnn64_9.dll",
        "cudnn_ops64_9.dll",
        "cudnn_graph64_9.dll",
        "cudnn_heuristic64_9.dll",
        "cudnn_engines_precompiled64_9.dll",
        "cudnn_engines_runtime_compiled64_9.dll",
        "cudnn_engines_tensor_ir64_9.dll",
        "cudnn_ext64_9.dll",
    )
    NVIDIA_LICENSE_PACKAGES = (
        "nvidia_cuda_runtime_cu12",
        "nvidia_cublas_cu12",
        "nvidia_cufft_cu12",
        "nvidia_nvjitlink_cu12",
        "nvidia_cuda_nvrtc_cu12",
        "nvidia_cudnn_cu12",
    )
    site_packages = Path(sysconfig.get_paths()["purelib"])
    nvidia_dlls = []
    for dll_name in NVIDIA_DLL_ALLOWLIST:
        matches = sorted((site_packages / "nvidia").glob(f"*/bin/{dll_name}"))
        if matches:
            nvidia_dlls.append(matches[0])
        else:
            print(f"PERINGATAN spec: DLL NVIDIA {dll_name} tidak ditemukan")
    binaries += [(str(dll), "onnxruntime/capi") for dll in nvidia_dlls]
    nvidia_licenses = []
    for package in NVIDIA_LICENSE_PACKAGES:
        nvidia_licenses += sorted(
            site_packages.glob(f"{package}-*.dist-info/licenses/*"))
    datas += [(str(license_file), "licenses/nvidia")
              for license_file in nvidia_licenses if license_file.is_file()]
    if nvidia_dlls:
        print(f"spec: {len(nvidia_dlls)} DLL NVIDIA CUDA/cuDNN ikut payload")
    else:
        print("PERINGATAN spec: DLL NVIDIA CUDA/cuDNN tidak ditemukan; "
              "payload GPU bisa fallback CPU bila sistem tidak punya CUDA/cuDNN")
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
