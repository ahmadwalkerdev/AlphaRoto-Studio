"""Unit tests packaging v1.3.2: PyInstaller onedir + installer NSIS.

Tes ini tidak membutuhkan Windows: argumen updater dan isi spec/script
diperiksa sebagai teks/kontrak. Bukti exe/installer Windows tetap harus
datang dari build di PC Windows/CI Windows.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_version_is_1_3_2():
    from alpha_roto import __version__

    assert __version__ == "1.3.2"
    assert '!define APP_VERSION "1.3.2"' in read("installer/AlphaRotoStudio.nsi")


def test_installer_always_creates_desktop_shortcuts():
    nsi = read("installer/AlphaRotoStudio.nsi")
    assert 'CreateShortcut "$DESKTOP\\${APP_NAME}.lnk"' in nsi
    assert 'CreateShortcut "$DESKTOP\\Alpha MOV Player.lnk"' in nsi
    assert "UnselectSection ${SEC_DESKTOP}" not in nsi


def test_updater_uses_nsis_silent_args():
    from alpha_roto.core.updater import installer_args

    args = installer_args(r"C:\Users\Ahmad\Downloads\AlphaRotoStudio-Setup-1.3.1.exe")
    assert args == [
        r"C:\Users\Ahmad\Downloads\AlphaRotoStudio-Setup-1.3.1.exe",
        "/S",
        "/RESTARTAPP=1",
    ]
    # Argumen Inno Setup lama tidak boleh kembali.
    assert "/SILENT" not in args and "/CLOSEAPPLICATIONS" not in args


def test_main_spec_is_shared_onedir_payload():
    spec = read("AlphaRotoStudio.spec")
    assert "exclude_binaries=True" in spec
    assert "MERGE(" in spec and "COLLECT(" in spec
    assert 'name="AlphaRotoStudio"' in spec
    assert 'name="AlphaMovPlayer"' in spec
    assert "main_exe" in spec and "player_exe" in spec
    # Onefile menaruh a.binaries/a.datas langsung ke EXE; jalur utama tidak.
    assert "a.binaries,\n    a.datas," not in spec


def test_player_spec_is_onedir():
    spec = read("AlphaMovPlayer.spec")
    assert "exclude_binaries=True" in spec
    assert "COLLECT(" in spec


def test_nsis_installer_is_per_user_and_preserves_appdata():
    nsi = read("installer/AlphaRotoStudio.nsi")
    assert "RequestExecutionLevel user" in nsi
    assert 'InstallDir "$LOCALAPPDATA\\Programs\\${APP_NAME}"' in nsi
    assert "!include \"MUI2.nsh\"" in nsi
    assert "Unicode True" in nsi
    # Non-solid wajib: payload CUDA besar membuat makensis 32-bit gagal
    # mmap datablock SOLID (Internal compiler error #12345, run #4/#5).
    assert "SetCompressor lzma" in nsi
    assert "/SOLID" not in nsi
    assert 'MUI_LANGUAGE "Indonesian"' in nsi
    assert 'MUI_LANGUAGE "English"' in nsi
    assert "WriteUninstaller" in nsi
    assert "CurrentVersion\\Uninstall\\AlphaRotoStudio" in nsi
    assert "VersionCompare" in nsi  # tolak downgrade senyap
    assert '"/RESTARTAPP="' in nsi
    # Data pengguna tidak boleh dihapus installer/uninstaller.
    assert 'RMDir /r "$LOCALAPPDATA\\AlphaRotoStudio"' not in nsi
    assert 'Delete "$LOCALAPPDATA\\AlphaRotoStudio' not in nsi


def test_build_scripts_use_nsis_not_inno():
    build = read("build_windows.bat")
    installer = read("build_installer.bat")
    assert "dist\\AlphaRotoStudio\\AlphaRotoStudio.exe" in build
    assert "dist\\AlphaRotoStudio\\AlphaMovPlayer.exe" in build
    assert "dist\\AlphaRotoStudio\\_internal" in build
    assert "makensis" in installer.lower()
    assert "NSIS.NSIS" in installer
    assert "AlphaRotoStudio.nsi" in installer
    assert "make_update_manifest.py" in installer
    for text in (build, installer, read("README.md")):
        assert "Inno Setup" not in text
        assert "onefile" not in text.lower().replace("bukan onefile", "")
    assert not (ROOT / "installer" / "AlphaRotoStudio.iss").exists()


def test_default_manifest_url_is_official_github_release(monkeypatch):
    from alpha_roto.core.updater import (DEFAULT_MANIFEST_URL,
                                         DEFAULT_UPDATE_MANIFEST_URL,
                                         ENV_MANIFEST_URL, UpdateConfig)

    expected = (
        "https://github.com/ahmadwalkerdev/AlphaRoto-Studio/"
        "releases/latest/download/update.json"
    )
    assert DEFAULT_UPDATE_MANIFEST_URL == expected
    assert DEFAULT_MANIFEST_URL == expected

    monkeypatch.delenv(ENV_MANIFEST_URL, raising=False)
    # Tanpa konfigurasi pengguna, Cek Update/cek otomatis langsung memakai
    # manifest GitHub resmi.
    assert UpdateConfig().effective_manifest_url() == expected
    # URL pilihan pengguna dan environment tetap bisa mengganti bawaan.
    custom = "https://example.com/update.json"
    assert UpdateConfig(manifest_url=custom).effective_manifest_url() == custom
    monkeypatch.setenv(ENV_MANIFEST_URL, "https://example.org/update.json")
    assert UpdateConfig(
        manifest_url=custom).effective_manifest_url() == (
            "https://example.org/update.json")


def test_github_release_workflow_contract():
    workflow = read(".github/workflows/release-windows.yml")
    for expected in (
        'tags:\n      - "v*"',
        "workflow_dispatch:",
        'default: "v1.3.2"',
        "branch main",
        "permissions:\n  contents: write",
        "runs-on: windows-latest",
        "actions/checkout@v4",
        "actions/setup-python@v5",
        'python-version: "3.12"',
        "pip install -r requirements-gpu.txt",
        '"pyinstaller>=6,<7" pytest',
        "python -m pytest -q",
        "alpha_roto.__version__",
        "python -m PyInstaller --clean --noconfirm AlphaRotoStudio.spec",
        "choco install nsis -y --no-progress",
        "https://github.com/ahmadwalkerdev/AlphaRoto-Studio/releases/download/$tag",
        "ALPHAROTO_UPDATE_BASE_URL",
        "tools\\make_update_manifest.py",
        "Get-FileHash",
        "GH_TOKEN: ${{ github.token }}",
        "gh release create",
        "gh release upload",
        "--clobber",
        "--target $env:GITHUB_SHA",
        "AlphaRotoStudio-Setup-$version.exe",
        "update.json",
    ):
        assert expected in workflow
    # CI tidak boleh berhenti menunggu prompt/pause.
    assert "pause" not in workflow.lower()
    assert "set /p" not in workflow.lower()
    assert "read-host" not in workflow.lower()


def test_gitignore_keeps_builds_and_models_out_of_repo():
    gitignore = read(".gitignore")
    for expected in (
        ".venv/",
        ".venv-gpu/",
        "dist/",
        "build/",
        "dist-installer/",
        "__pycache__/",
        ".pytest_cache/",
        "models/*",
        "!models/.gitkeep",
        "*.onnx",
    ):
        assert expected in gitignore
    assert (ROOT / "models" / ".gitkeep").is_file()


def test_gpu_requirements_and_spec_bundle_cuda12_cudnn9_dlls():
    req = read("requirements-gpu.txt")
    assert "onnxruntime-gpu[cuda,cudnn]>=1.21,<1.27" in req
    spec = read("AlphaRotoStudio.spec")
    # Glob semua DLL NVIDIA membuat payload >1,9 GB dan makensis gagal
    # memory-map; spec wajib allowlist eksplisit dependensi CUDA EP + RVM.
    assert '"nvidia").glob("*/bin/*.dll")' not in spec
    assert "NVIDIA_DLL_ALLOWLIST" in spec
    for dll in ("cudart64_12.dll", "cublas64_12.dll", "cublasLt64_12.dll",
                "cufft64_11.dll", "nvJitLink_120_0.dll",
                "nvrtc64_120_0.dll", "cudnn64_9.dll", "cudnn_cnn64_9.dll",
                "cudnn_ops64_9.dll", "cudnn_graph64_9.dll",
                "cudnn_heuristic64_9.dll",
                "cudnn_engines_precompiled64_9.dll",
                "cudnn_engines_runtime_compiled64_9.dll",
                "cudnn_engines_tensor_ir64_9.dll", "cudnn_ext64_9.dll"):
        assert dll in spec
    # Tidak dipakai RVM/provider: RNN/CTC/attention, duplikat NVRTC alt,
    # dan cuRAND tidak boleh ikut payload lagi.
    for dll in ("cudnn_adv64_9.dll", "nvrtc64_120_0.alt.dll",
                "curand64_10.dll"):
        assert dll not in spec
    assert '"onnxruntime/capi"' in spec
    workflow = read(".github/workflows/release-windows.yml")
    for dll in ("onnxruntime_providers_cuda.dll", "cudart64_12.dll",
                "cublasLt64_12.dll", "cudnn64_9.dll"):
        assert dll in workflow
