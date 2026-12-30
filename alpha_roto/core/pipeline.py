"""Pipeline pemrosesan satu video: decode -> matte -> pipe RGBA -> FFmpeg/PNG."""
from __future__ import annotations

import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from . import chroma
from .ffmpeg_tools import (build_audio_extract_command, build_export_command,
                           find_ffmpeg, unique_output_path)
from .rvm import RVMRunner, find_existing_model
from .settings import ProcessingSettings, hex_to_rgb
from .video import VideoInfo, detect_audio, probe_video

ProgressCb = Callable[[int, int, float], None]  # frame, total, eta_detik
LogCb = Callable[[str], None]


class CancelledError(RuntimeError):
    pass


@dataclass
class ProcessResult:
    input_path: Path
    output_path: Path
    frames_done: int
    seconds: float
    provider: str = ""


def matte_frame_with_ai_alpha(
        frame_bgr: np.ndarray, settings: ProcessingSettings,
        ai_alpha: np.ndarray | None = None,
        ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Hitung matte dari alpha AI yang sudah tersedia.

    Ini satu-satunya logika penggabungan matte untuk pipeline dan preview
    UI. Mengembalikan ``(frame_bgr_despill, alpha, spill_map)``.
    ``ai_alpha`` wajib untuk mode AI/Hybrid dan diabaikan mode Chroma.
    """
    settings.validate()
    key_rgb = hex_to_rgb(settings.key_color)
    if settings.mode == "chroma":
        alpha = chroma.key_alpha(frame_bgr, key_rgb, settings.similarity,
                                 settings.smoothness)
        alpha = chroma.adjust_edges(
            alpha, settings.edge_adjust, settings.feather_px)
    elif settings.mode in ("ai", "hybrid"):
        if ai_alpha is None:
            raise RuntimeError("Mode AI/Hybrid membutuhkan model RVM (.onnx).")
        alpha = np.clip(ai_alpha, 0.0, 1.0).astype(np.float32)
        if settings.mode == "hybrid":
            key_map = chroma.key_alpha(frame_bgr, key_rgb, settings.similarity,
                                       settings.smoothness)
            alpha = chroma.hybrid_alpha(alpha, key_map)
            # Base Hybrid diselesaikan dengan edge/feather pengguna dulu.
            alpha = chroma.adjust_edges(
                alpha, settings.edge_adjust, settings.feather_px)
            if settings.detail_rescue:
                # Jalur detail terpisah: Chroma lebih agresif, erode -1 dan
                # feather 0,5 px, lalu hanya menambah alpha lewat mask.
                detail = chroma.key_alpha(
                    frame_bgr, key_rgb, settings.detail_similarity,
                    settings.detail_smoothness)
                detail = chroma.adjust_edges(detail, -1, 0.5)
                alpha = chroma.detail_rescue_alpha(
                    frame_bgr, alpha, detail, key_rgb,
                    settings.detail_strength, settings.detail_level)
        else:
            alpha = chroma.adjust_edges(
                alpha, settings.edge_adjust, settings.feather_px)
    else:
        raise ValueError(f"Mode tidak dikenal: {settings.mode}")
    fg, spill = chroma.despill(frame_bgr, key_rgb, settings.despill)
    return fg, alpha, spill


def matte_frame(frame_bgr: np.ndarray, settings: ProcessingSettings,
                runner: RVMRunner | None,
                stabilizer: chroma.TemporalStabilizer | None,
                ) -> tuple[np.ndarray, np.ndarray]:
    """Hitung (frame_bgr_despill, alpha) untuk satu frame sesuai mode."""
    ai_alpha = None
    if settings.mode in ("ai", "hybrid"):
        if runner is None:
            raise RuntimeError("Mode AI/Hybrid membutuhkan model RVM (.onnx).")
        ai_alpha = runner.process(frame_bgr, settings.downsample)
        if stabilizer is not None:
            ai_alpha = stabilizer(ai_alpha)
    fg, alpha, _spill = matte_frame_with_ai_alpha(
        frame_bgr, settings, ai_alpha)
    return fg, alpha


def process_video(input_path: str | Path, settings: ProcessingSettings,
                  progress: ProgressCb | None = None,
                  log: LogCb | None = None,
                  cancel: threading.Event | None = None,
                  output_path: Path | None = None) -> ProcessResult:
    log = log or (lambda _m: None)
    cancel = cancel or threading.Event()
    settings = settings.validate()
    src = Path(input_path)
    info: VideoInfo = probe_video(src)
    out = output_path or unique_output_path(src, settings)
    log(f"Input : {src.name} ({info.summary()})")
    log(f"Output: {out}")

    runner: RVMRunner | None = None
    provider = ""
    if settings.mode in ("ai", "hybrid"):
        model = find_existing_model(settings.model_path)
        if model is None:
            raise FileNotFoundError(
                "Model RVM belum ada. Unduh model FP16/FP32 lewat panel Model AI "
                "atau pilih file .onnx manual terlebih dahulu.")
        runner = RVMRunner(model, settings.provider, log=log)
        provider = runner.provider
    stabilizer = chroma.TemporalStabilizer(settings.temporal) \
        if settings.mode in ("ai", "hybrid") else None

    ffmpeg_exe = find_ffmpeg()
    with_audio = False
    if settings.keep_audio:
        if ffmpeg_exe:
            with_audio = detect_audio(ffmpeg_exe, src)
            log("Audio asli: terdeteksi, akan dipertahankan." if with_audio
                else "Audio asli: tidak ada stream audio; lanjut tanpa audio.")
        else:
            log("PERINGATAN: FFmpeg tidak ditemukan; audio tidak bisa dipertahankan.")
    else:
        log("Audio: dimatikan (mute) sesuai pengaturan.")

    cap = cv2.VideoCapture(str(src))
    if not cap.isOpened():
        raise ValueError(f"Tidak bisa membuka video: {src}")

    proc: subprocess.Popen | None = None
    frames_done = 0
    started = time.monotonic()
    try:
        if settings.export_format in ("webm", "mov"):
            if not ffmpeg_exe:
                raise RuntimeError(
                    "FFmpeg tidak ditemukan. Pasang imageio-ffmpeg atau letakkan "
                    "ffmpeg.exe di samping aplikasi / PATH.")
            cmd = build_export_command(ffmpeg_exe, settings, src, out,
                                       info.width, info.height, info.fps,
                                       with_audio)
            log("FFmpeg: " + " ".join(cmd))
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                                    stdout=subprocess.DEVNULL,
                                    stderr=subprocess.PIPE)
        else:
            out.mkdir(parents=True, exist_ok=True)

        total = max(info.frame_count, 0)
        while True:
            if cancel.is_set():
                raise CancelledError("Dibatalkan pengguna.")
            ok, frame = cap.read()
            if not ok or frame is None:
                break
            fg, alpha = matte_frame(frame, settings, runner, stabilizer)
            rgba = chroma.compose_rgba(fg, alpha)
            if proc is not None:
                assert proc.stdin is not None
                try:
                    proc.stdin.write(rgba.tobytes())
                except (BrokenPipeError, OSError) as exc:
                    err = ""
                    if proc.stderr:
                        err = proc.stderr.read().decode("utf-8", "replace")[-2000:]
                    raise RuntimeError(f"FFmpeg berhenti saat menulis frame: {exc}\n{err}")
            else:
                bgra = cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA)
                target = out / f"{src.stem}_{frames_done:06d}.png"
                if not cv2.imwrite(str(target), bgra):
                    raise RuntimeError(f"Gagal menulis PNG: {target}")
            frames_done += 1
            if progress:
                elapsed = time.monotonic() - started
                eta = (elapsed / frames_done * (total - frames_done)
                       if total > frames_done else 0.0)
                progress(frames_done, total, max(eta, 0.0))

        if frames_done == 0:
            raise ValueError(f"Video tidak memiliki frame yang bisa dibaca: {src}")

        if proc is not None:
            assert proc.stdin is not None
            proc.stdin.close()
            err = proc.stderr.read().decode("utf-8", "replace") if proc.stderr else ""
            rc = proc.wait()
            proc = None
            if rc != 0:
                raise RuntimeError(f"FFmpeg gagal (kode {rc}):\n{err[-2000:]}")
        elif settings.export_format == "png" and with_audio and ffmpeg_exe:
            wav = out / f"{src.stem}_audio.wav"
            r = subprocess.run(build_audio_extract_command(ffmpeg_exe, src, wav),
                               capture_output=True, text=True)
            if r.returncode == 0 and wav.exists():
                log(f"Audio pendamping PNG: {wav.name}")
            else:
                log(f"PERINGATAN: ekstraksi audio gagal: {(r.stderr or '')[-500:]}")
    except BaseException:
        if proc is not None:
            try:
                if proc.stdin:
                    proc.stdin.close()
            except Exception:
                pass
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
        # Bersihkan output parsial agar tidak dikira hasil jadi.
        if settings.export_format in ("webm", "mov") and out.exists():
            out.unlink(missing_ok=True)
            log(f"Output parsial dibersihkan: {out.name}")
        raise
    finally:
        cap.release()

    seconds = time.monotonic() - started
    log(f"Selesai: {frames_done} frame dalam {seconds:.1f} dtk -> {out}")
    return ProcessResult(src, out, frames_done, seconds, provider)
