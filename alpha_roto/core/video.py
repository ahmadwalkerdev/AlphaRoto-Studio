"""Metadata video & pencarian file (tanpa ffprobe)."""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import cv2

VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm", ".mkv"}


@dataclass
class VideoInfo:
    path: Path
    width: int
    height: int
    fps: float
    frame_count: int
    has_audio: bool | None = None  # None = belum diperiksa

    @property
    def duration_s(self) -> float:
        return self.frame_count / self.fps if self.fps > 0 else 0.0

    @property
    def megapixels(self) -> float:
        return self.width * self.height / 1_000_000.0

    def summary(self) -> str:
        return (f"{self.width}x{self.height} • {self.fps:.2f} fps • "
                f"{self.duration_s:.1f} dtk • {self.frame_count} frame")


def probe_video(path: str | Path) -> VideoInfo:
    p = Path(path)
    cap = cv2.VideoCapture(str(p))
    try:
        if not cap.isOpened():
            raise ValueError(f"Tidak bisa membuka video: {p}")
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = float(cap.get(cv2.CAP_PROP_FPS))
        frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    finally:
        cap.release()
    if width <= 0 or height <= 0:
        raise ValueError(f"Resolusi video tidak valid ({width}x{height}): {p}")
    if not (fps > 0) or fps != fps or fps > 1000:  # NaN / tidak masuk akal
        fps = 30.0
    if frames <= 0:
        frames = 0
    return VideoInfo(path=p, width=width, height=height, fps=fps, frame_count=frames)


def detect_audio(ffmpeg_exe: str, path: str | Path) -> bool:
    """Deteksi stream audio lewat `ffmpeg -i` (imageio-ffmpeg tanpa ffprobe)."""
    try:
        proc = subprocess.run(
            [ffmpeg_exe, "-hide_banner", "-i", str(path)],
            capture_output=True, text=True, timeout=30,
        )
        return bool(re.search(r"Stream #\d+:\d+.*: Audio:", proc.stderr or ""))
    except Exception:
        return False


def collect_videos(paths: list[str | Path], recursive: bool = True) -> list[Path]:
    """Kumpulkan file video dari daftar file/folder, urut dan tanpa duplikat."""
    found: list[Path] = []
    seen: set[str] = set()
    for raw in paths:
        p = Path(raw)
        candidates: list[Path] = []
        if p.is_dir():
            it = p.rglob("*") if recursive else p.glob("*")
            candidates = sorted(f for f in it if f.is_file())
        elif p.is_file():
            candidates = [p]
        for f in candidates:
            if f.suffix.lower() in VIDEO_EXTENSIONS:
                key = str(f.resolve()) if f.exists() else str(f)
                if key not in seen:
                    seen.add(key)
                    found.append(f)
    return found


def estimate_seconds(info: VideoInfo, mode: str, provider: str = "auto") -> float:
    """Perkiraan kasar waktu proses (detik) sebelum proses berjalan."""
    frames = max(info.frame_count, 1)
    mp = max(info.megapixels, 0.05)
    if mode == "chroma":
        per_frame = 0.006 * mp + 0.004
    elif mode == "ai":
        per_frame = (0.035 * mp + 0.01) if provider in ("auto", "cuda") else (0.30 * mp + 0.05)
    else:  # hybrid
        per_frame = (0.045 * mp + 0.012) if provider in ("auto", "cuda") else (0.32 * mp + 0.06)
    return frames * per_frame


def format_duration(seconds: float) -> str:
    if seconds < 60:
        return f"~{seconds:.0f} dtk"
    m, s = divmod(int(round(seconds)), 60)
    if m < 60:
        return f"~{m} mnt {s} dtk"
    h, m = divmod(m, 60)
    return f"~{h} jam {m} mnt"
