"""Pengaturan pemrosesan + preset JSON (auto-save)."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

MODES = ("chroma", "ai", "hybrid")
EXPORT_FORMATS = ("webm", "mov", "png")
PROVIDERS = ("auto", "cuda", "cpu")
DETAIL_LEVELS = ("balanced", "strong")


def app_data_dir() -> Path:
    """Folder data aplikasi per-pengguna (preset & model), aman untuk .exe."""
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        root = Path(base) if base else Path.home() / "AppData" / "Local"
        return root / "AlphaRotoStudio"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "AlphaRotoStudio"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "AlphaRotoStudio"


def models_dir() -> Path:
    """Folder model: ./models di samping aplikasi bila ada, selain itu AppData."""
    local = Path.cwd() / "models"
    if local.is_dir() and os.access(local, os.W_OK):
        return local
    d = app_data_dir() / "models"
    d.mkdir(parents=True, exist_ok=True)
    return d


def preset_path() -> Path:
    d = app_data_dir()
    d.mkdir(parents=True, exist_ok=True)
    return d / "preset.json"


@dataclass
class ProcessingSettings:
    mode: str = "chroma"               # chroma | ai | hybrid
    key_color: str = "#00b140"         # hex RGB warna background
    similarity: float = 0.10           # tolerance chroma key (0..1)
    smoothness: float = 0.12           # lebar transisi alpha (feather warna)
    despill: float = 0.85              # kekuatan spill suppression 0..1
    feather_px: float = 1.0            # blur tepi alpha (piksel)
    edge_adjust: int = 0               # -5..5 erode(-)/dilate(+)
    temporal: float = 0.35             # anti-flicker AI/hybrid 0..0.9
    detail_rescue: bool = False        # masking detail Chroma di mode Hybrid
    detail_level: str = "balanced"     # balanced (E) | strong (F)
    detail_strength: float = 0.92      # kekuatan rescue detail 0..1
    detail_similarity: float = 0.12    # similarity jalur Chroma detail
    detail_smoothness: float = 0.08    # smoothness jalur Chroma detail
    downsample: float = 0.0            # 0 = otomatis
    provider: str = "auto"             # auto | cuda | cpu
    model_path: str = ""
    export_format: str = "webm"        # webm | mov | png
    crf: int = 18                      # WebM VP9 (0..63, makin kecil makin bagus)
    bitrate_kbps: int = 0              # 0 = mode CRF; >0 = target bitrate
    keep_audio: bool = True
    output_dir: str = ""               # kosong = folder sama dengan input
    recursive_folder: bool = True

    def validate(self) -> "ProcessingSettings":
        if self.mode not in MODES:
            self.mode = "chroma"
        if self.export_format not in EXPORT_FORMATS:
            self.export_format = "webm"
        if self.provider not in PROVIDERS:
            self.provider = "auto"
        self.similarity = min(max(float(self.similarity), 0.0), 0.9)
        self.smoothness = min(max(float(self.smoothness), 0.001), 0.9)
        self.despill = min(max(float(self.despill), 0.0), 1.0)
        self.feather_px = min(max(float(self.feather_px), 0.0), 10.0)
        self.edge_adjust = int(min(max(int(self.edge_adjust), -5), 5))
        self.temporal = min(max(float(self.temporal), 0.0), 0.9)
        if isinstance(self.detail_rescue, str):
            self.detail_rescue = self.detail_rescue.strip().lower() in (
                "1", "true", "yes", "ya", "on")
        else:
            self.detail_rescue = bool(self.detail_rescue)
        if self.detail_level not in DETAIL_LEVELS:
            self.detail_level = "balanced"
        self.detail_strength = min(max(float(self.detail_strength), 0.0), 1.0)
        self.detail_similarity = min(
            max(float(self.detail_similarity), 0.0), 0.9)
        self.detail_smoothness = min(
            max(float(self.detail_smoothness), 0.001), 0.9)
        self.downsample = min(max(float(self.downsample), 0.0), 1.0)
        self.crf = int(min(max(int(self.crf), 0), 63))
        self.bitrate_kbps = int(max(int(self.bitrate_kbps), 0))
        hex_to_rgb(self.key_color)  # raise ValueError bila tidak valid
        return self

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "ProcessingSettings":
        known = {f.name for f in cls.__dataclass_fields__.values()}  # type: ignore[attr-defined]
        clean = {k: v for k, v in (data or {}).items() if k in known}
        return cls(**clean).validate()


def apply_white_avatar_cable_preset(
        settings: ProcessingSettings) -> ProcessingSettings:
    """Terapkan preset avatar background putih + masking kabel/panel.

    Hybrid menjaga tubuh/kaus putih/rambut, lalu jalur Chroma detail
    menyelamatkan kabel dan panel berwarna/gelap. Pilihan pengguna yang
    tidak berkaitan (model, provider, folder output, audio, CRF/bitrate,
    dan rekursi folder) sengaja dipertahankan.
    """
    settings.mode = "hybrid"
    settings.key_color = "#ffffff"
    settings.similarity = 0.07
    settings.smoothness = 0.10
    settings.despill = 0.15
    settings.feather_px = 0.7
    settings.edge_adjust = 0
    settings.temporal = 0.45
    settings.downsample = 0.0
    settings.detail_rescue = True
    settings.detail_level = "balanced"
    settings.detail_strength = 0.92
    settings.detail_similarity = 0.12
    settings.detail_smoothness = 0.08
    settings.export_format = "mov"
    return settings.validate()


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    s = (value or "").strip().lstrip("#")
    if len(s) != 6:
        raise ValueError(f"Warna hex tidak valid: {value!r} (contoh: #00b140)")
    try:
        return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
    except ValueError as exc:
        raise ValueError(f"Warna hex tidak valid: {value!r}") from exc


def rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    r, g, b = (min(max(int(c), 0), 255) for c in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def save_preset(settings: ProcessingSettings, path: Path | None = None) -> Path:
    p = path or preset_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(settings.validate().to_dict(), indent=2), encoding="utf-8")
    tmp.replace(p)
    return p


def load_preset(path: Path | None = None) -> ProcessingSettings:
    p = path or preset_path()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return ProcessingSettings.from_dict(data)
    except Exception:
        return ProcessingSettings()
