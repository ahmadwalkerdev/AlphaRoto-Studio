"""CLI headless untuk pengujian & otomasi: python -m alpha_roto.cli ..."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .core.pipeline import process_video
from .core.rvm import download_model
from .core.settings import (ProcessingSettings,
                            apply_white_avatar_cable_preset)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="alpha-roto", description="AlphaRoto Studio CLI")
    ap.add_argument("input", nargs="?", help="Video input")
    ap.add_argument("--mode", choices=["chroma", "ai", "hybrid"], default="chroma")
    ap.add_argument("--format", choices=["webm", "mov", "png"], default="webm")
    ap.add_argument("--key", default="#00b140", help="Warna key hex")
    ap.add_argument("--similarity", type=float, default=0.10)
    ap.add_argument("--smoothness", type=float, default=0.12)
    ap.add_argument("--despill", type=float, default=0.85)
    ap.add_argument("--feather", type=float, default=1.0)
    ap.add_argument("--edge", type=int, default=0)
    ap.add_argument("--temporal", type=float, default=0.35)
    ap.add_argument("--detail-rescue", action="store_true",
                    help="Aktifkan masking detail Chroma (mode Hybrid)")
    ap.add_argument("--detail-level", choices=["balanced", "strong"],
                    default="balanced",
                    help="balanced=Seimbang (E), strong=Kuat (F)")
    ap.add_argument("--detail-strength", type=float, default=None,
                    help="Bawaan 0.92 untuk E dan 1.00 untuk F")
    ap.add_argument("--detail-similarity", type=float, default=0.12)
    ap.add_argument("--detail-smoothness", type=float, default=0.08)
    ap.add_argument("--preset-avatar-putih", action="store_true",
                    help="Preset Hybrid background putih + masking kabel/panel")
    ap.add_argument("--crf", type=int, default=18)
    ap.add_argument("--bitrate", type=int, default=0, help="kbps; 0 = CRF")
    ap.add_argument("--no-audio", action="store_true")
    ap.add_argument("--output-dir", default="")
    ap.add_argument("--model", default="", help="Path file .onnx RVM")
    ap.add_argument("--provider", choices=["auto", "cuda", "cpu"], default="auto")
    ap.add_argument("--download-model", choices=["fp16", "fp32"],
                    help="Unduh model RVM resmi lalu keluar")
    args = ap.parse_args(argv)

    if args.download_model:
        path = download_model(args.download_model,
                              progress=lambda d, t: print(f"\r{d/1e6:.1f}/{t/1e6:.1f} MB", end=""),
                              log=print)
        print(f"\nModel siap: {path}")
        return 0
    if not args.input:
        ap.error("input video wajib diisi (atau pakai --download-model)")

    detail_strength = args.detail_strength
    if detail_strength is None:
        detail_strength = 1.00 if args.detail_level == "strong" else 0.92
    settings = ProcessingSettings(
        mode=args.mode, export_format=args.format, key_color=args.key,
        similarity=args.similarity, smoothness=args.smoothness,
        despill=args.despill, feather_px=args.feather, edge_adjust=args.edge,
        temporal=args.temporal, detail_rescue=args.detail_rescue,
        detail_level=args.detail_level, detail_strength=detail_strength,
        detail_similarity=args.detail_similarity,
        detail_smoothness=args.detail_smoothness,
        crf=args.crf, bitrate_kbps=args.bitrate,
        keep_audio=not args.no_audio, output_dir=args.output_dir,
        model_path=args.model, provider=args.provider)
    if args.preset_avatar_putih:
        # Preset sekali klik selalu Seimbang (E); model/provider/output
        # dari argumen CLI dipertahankan.
        settings = apply_white_avatar_cable_preset(settings)
    try:
        result = process_video(
            Path(args.input), settings,
            progress=lambda f, t, eta: print(f"\rFrame {f}/{t} ETA {eta:.0f}s", end=""),
            log=print)
    except Exception as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        return 1
    print(f"\nOutput: {result.output_path} ({result.frames_done} frame)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
