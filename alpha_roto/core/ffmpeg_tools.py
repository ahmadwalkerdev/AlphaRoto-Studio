"""Penemuan FFmpeg & pembangunan perintah export alpha asli."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from .settings import ProcessingSettings

EXTENSIONS = {"webm": ".webm", "mov": ".mov", "png": ""}


def find_ffmpeg() -> str | None:
    """Urutan: imageio-ffmpeg (bawaan) -> ffmpeg di samping aplikasi -> PATH."""
    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            return exe
    except Exception:
        pass
    name = "ffmpeg.exe" if sys.platform.startswith("win") else "ffmpeg"
    for base in (Path(sys.executable).parent, Path.cwd()):
        cand = base / name
        if cand.exists():
            return str(cand)
    return shutil.which("ffmpeg")


def ffmpeg_version(ffmpeg_exe: str) -> str:
    try:
        out = subprocess.run([ffmpeg_exe, "-version"], capture_output=True,
                             text=True, timeout=15)
        return (out.stdout or "").splitlines()[0].strip()
    except Exception as exc:  # jangan sembunyikan error
        return f"(gagal membaca versi FFmpeg: {exc})"


def unique_output_path(input_path: Path, settings: ProcessingSettings) -> Path:
    """Nama output unik; tidak pernah menimpa file yang sudah ada diam-diam."""
    out_dir = Path(settings.output_dir) if settings.output_dir else input_path.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{input_path.stem}_alpha"
    if settings.export_format == "png":
        candidate = out_dir / stem
        n = 2
        while candidate.exists() and any(candidate.iterdir()):
            candidate = out_dir / f"{stem}_{n}"
            n += 1
        return candidate
    ext = EXTENSIONS[settings.export_format]
    candidate = out_dir / f"{stem}{ext}"
    n = 2
    while candidate.exists():
        candidate = out_dir / f"{stem}_{n}{ext}"
        n += 1
    return candidate


def build_export_command(ffmpeg_exe: str, settings: ProcessingSettings,
                         input_path: Path, output_path: Path,
                         width: int, height: int, fps: float,
                         with_audio: bool) -> list[str]:
    """Perintah FFmpeg: stdin raw RGBA (+ audio dari input asli) -> alpha asli.

    Resolusi ganjil: WebM yuva420p butuh dimensi genap, jadi frame di-pad
    transparan 1 piksel di kanan/bawah (tanpa distorsi/crop isi).
    """
    cmd = [ffmpeg_exe, "-hide_banner", "-loglevel", "error", "-nostdin",
           "-f", "rawvideo", "-pix_fmt", "rgba",
           "-s", f"{width}x{height}", "-r", f"{fps:.6f}", "-i", "pipe:0"]
    if with_audio:
        cmd += ["-i", str(input_path)]

    if settings.export_format == "webm":
        cmd += ["-filter_complex",
                # format=yuva420p WAJIB eksplisit: tanpa itu negosiasi format
                # filter bisa membuang alpha sebelum encoder VP9.
                "[0:v]pad=ceil(iw/2)*2:ceil(ih/2)*2:0:0:color=black@0,"
                "format=yuva420p[v]",
                "-map", "[v]"]
        if with_audio:
            cmd += ["-map", "1:a:0?"]
        cmd += ["-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p",
                "-deadline", "good", "-cpu-used", "2", "-row-mt", "1",
                "-auto-alt-ref", "0"]
        if settings.bitrate_kbps > 0:
            cmd += ["-b:v", f"{settings.bitrate_kbps}k", "-crf", str(settings.crf)]
        else:
            cmd += ["-b:v", "0", "-crf", str(settings.crf)]
        if with_audio:
            cmd += ["-c:a", "libopus", "-b:a", "160k", "-shortest"]
    elif settings.export_format == "mov":
        cmd += ["-map", "0:v"]
        if with_audio:
            cmd += ["-map", "1:a:0?"]
        cmd += ["-c:v", "prores_ks", "-profile:v", "4444",
                "-pix_fmt", "yuva444p10le", "-vendor", "apl0"]
        if with_audio:
            cmd += ["-c:a", "pcm_s16le", "-shortest"]
    else:
        raise ValueError("Format PNG sequence tidak memakai perintah FFmpeg video.")

    cmd += ["-y", str(output_path)]
    return cmd


def build_audio_extract_command(ffmpeg_exe: str, input_path: Path,
                                output_wav: Path) -> list[str]:
    """Ekstrak audio asli sebagai WAV (pendamping PNG sequence)."""
    return [ffmpeg_exe, "-hide_banner", "-loglevel", "error", "-nostdin",
            "-i", str(input_path), "-map", "0:a:0?",
            "-c:a", "pcm_s16le", "-y", str(output_wav)]
