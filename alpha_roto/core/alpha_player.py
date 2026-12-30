"""Core Alpha MOV Player: probe alpha, decode RGBA, background, statistik.

Modul ini sengaja bebas GUI agar logika penentuan "background sudah hilang
atau belum" bisa diuji tanpa membuka jendela. Decode frame memakai FFmpeg
yang sama dengan AlphaRoto Studio (imageio-ffmpeg), sehingga alpha ProRes
4444 dan VP9 WebM dibaca apa adanya, bukan ditebak dari ekstensi file.
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

PLAYER_EXTENSIONS = {".mov", ".webm", ".mkv", ".mp4", ".m4v", ".avi"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}

# Preset background untuk inspeksi alpha. Checker adalah preset utama;
# warna ekstrem membantu melihat halo/fringe yang tersisa di tepi subjek.
BACKGROUND_PRESETS: tuple[dict, ...] = (
    {"id": "checker_light", "label": "Checker Terang", "kind": "checker",
     "colors": ((238, 238, 238), (176, 176, 176))},
    {"id": "checker_dark", "label": "Checker Gelap", "kind": "checker",
     "colors": ((74, 78, 86), (34, 37, 43))},
    {"id": "black", "label": "Hitam", "kind": "solid", "colors": ((0, 0, 0),)},
    {"id": "white", "label": "Putih", "kind": "solid", "colors": ((255, 255, 255),)},
    {"id": "green", "label": "Hijau Chroma", "kind": "solid", "colors": ((0, 177, 64),)},
    {"id": "magenta", "label": "Magenta", "kind": "solid", "colors": ((255, 0, 255),)},
    {"id": "blue", "label": "Biru", "kind": "solid", "colors": ((0, 90, 255),)},
    {"id": "red", "label": "Merah", "kind": "solid", "colors": ((220, 30, 40),)},
    {"id": "gray", "label": "Abu Studio", "kind": "solid", "colors": ((128, 128, 128),)},
    {"id": "gradient", "label": "Gradasi Studio", "kind": "gradient",
     "colors": ((38, 52, 84), (12, 14, 20))},
    {"id": "custom_color", "label": "Warna Custom", "kind": "custom_color",
     "colors": ((32, 180, 190),)},
    {"id": "custom_image", "label": "Gambar Custom", "kind": "custom_image",
     "colors": ((24, 26, 31),)},
)
PRESET_BY_ID = {p["id"]: p for p in BACKGROUND_PRESETS}

_ALPHA_PIX_FMTS = (
    "yuva", "rgba", "bgra", "argb", "abgr", "gbrap", "graya", "ya8", "ya16",
    "pal8",  # palet bisa membawa transparansi; statistik frame yang menentukan
)


@dataclass
class AlphaVideoInfo:
    path: Path
    width: int
    height: int
    fps: float
    duration_s: float
    codec: str
    pixel_format: str
    has_alpha_stream: bool
    has_audio: bool
    raw_probe: str = ""

    @property
    def frame_count(self) -> int:
        return max(1, int(round(self.duration_s * self.fps))) if self.fps > 0 else 1

    def summary(self) -> str:
        alpha = "alpha stream: YA" if self.has_alpha_stream else "alpha stream: TIDAK"
        return (f"{self.width}x{self.height} • {self.fps:.2f} fps • "
                f"{self.duration_s:.2f} dtk • {self.codec} • "
                f"{self.pixel_format} • {alpha}")


@dataclass
class AlphaStats:
    transparent_pct: float      # alpha <= 15
    semi_pct: float             # 16..239
    opaque_pct: float           # alpha >= 240
    mean_alpha: float           # 0..255
    min_alpha: int
    max_alpha: int
    corner_alpha: float         # rata-rata alpha empat sudut
    verdict: str
    verdict_detail: str
    level: str                  # good | warn | bad | unknown


def _parse_duration(text: str) -> float:
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
    if not m:
        return 0.0
    h, minute, sec = int(m.group(1)), int(m.group(2)), float(m.group(3))
    return h * 3600 + minute * 60 + sec


def parse_ffmpeg_probe(path: str | Path, stderr_text: str) -> AlphaVideoInfo:
    """Parse output `ffmpeg -i` (imageio-ffmpeg tidak membawa ffprobe)."""
    text = stderr_text or ""
    video_line = ""
    for line in text.splitlines():
        if re.search(r"Stream #\d+:\d+.*:\s*Video:", line):
            video_line = line.strip()
            break
    if not video_line:
        raise ValueError("Stream video tidak ditemukan. File mungkin rusak "
                         "atau bukan video yang didukung FFmpeg.")

    codec_m = re.search(r"Video:\s*([A-Za-z0-9_]+)", video_line)
    codec = codec_m.group(1) if codec_m else "tidak diketahui"

    # Pixel format adalah token sesudah codec (dan tag opsional dalam kurung).
    pix = "tidak diketahui"
    after_codec = video_line.split("Video:", 1)[1]
    parts = [p.strip() for p in after_codec.split(",")]
    if len(parts) > 1:
        pix = re.split(r"[\s(]", parts[1])[0].strip() or pix

    size_m = re.search(r"\b(\d{2,5})x(\d{2,5})\b", video_line)
    if not size_m:
        raise ValueError(f"Resolusi video tidak terbaca dari probe: {video_line}")
    width, height = int(size_m.group(1)), int(size_m.group(2))

    fps = 30.0
    fps_m = re.search(r"(\d+(?:\.\d+)?)\s*fps\b", video_line)
    if fps_m:
        fps = float(fps_m.group(1))
    if not (0 < fps <= 240):
        fps = 30.0

    pix_l = pix.lower()
    has_alpha = any(pix_l.startswith(prefix) for prefix in _ALPHA_PIX_FMTS)
    # VP9 alpha WebM menyimpan alpha sebagai side channel: probe bawaan
    # melaporkan yuv420p, tetapi metadata alpha_mode=1 menandainya dan
    # decoder libvpx-vp9 mengembalikan yuva420p/RGBA yang benar.
    if re.search(r"alpha_mode\s*:\s*1\b", text):
        has_alpha = True
        if codec.lower() == "vp9" and pix_l == "yuv420p":
            pix = "yuva420p (alpha_mode)"
    has_audio = bool(re.search(r"Stream #\d+:\d+.*:\s*Audio:", text))
    return AlphaVideoInfo(
        path=Path(path), width=width, height=height, fps=fps,
        duration_s=_parse_duration(text), codec=codec, pixel_format=pix,
        has_alpha_stream=has_alpha, has_audio=has_audio, raw_probe=text,
    )


def probe_alpha_video(ffmpeg_exe: str, path: str | Path) -> AlphaVideoInfo:
    p = Path(path)
    if not p.is_file():
        raise ValueError(f"File tidak ditemukan: {p}")
    proc = subprocess.run(
        [ffmpeg_exe, "-hide_banner", "-i", str(p)],
        capture_output=True, text=True, timeout=30,
    )
    return parse_ffmpeg_probe(p, proc.stderr or "")


def build_decode_command(ffmpeg_exe: str, info: AlphaVideoInfo,
                         start_s: float = 0.0) -> list[str]:
    """Perintah decode RGBA mentah ke pipe, mulai dari detik tertentu.

    VP9 alpha WebM wajib memakai decoder libvpx-vp9; decoder VP9 bawaan
    FFmpeg membuang alpha sehingga background tampak hitam/opaque.
    """
    cmd = [ffmpeg_exe, "-hide_banner", "-loglevel", "error", "-nostdin"]
    if info.codec.lower() == "vp9":
        cmd += ["-c:v", "libvpx-vp9"]
    if start_s > 0:
        cmd += ["-ss", f"{start_s:.6f}"]
    cmd += ["-i", str(info.path), "-map", "0:v:0", "-an",
            "-f", "rawvideo", "-pix_fmt", "rgba", "pipe:1"]
    return cmd


def make_background(preset_id: str, width: int, height: int,
                    checker_size: int = 24,
                    custom_color: tuple[int, int, int] = (32, 180, 190),
                    custom_image_rgb: np.ndarray | None = None) -> np.ndarray:
    """Buat background RGB seukuran frame untuk preset terpilih."""
    preset = PRESET_BY_ID.get(preset_id, PRESET_BY_ID["checker_light"])
    kind = preset["kind"]
    if kind == "checker":
        size = max(4, int(checker_size))
        yy, xx = np.mgrid[0:height, 0:width]
        mask = ((xx // size) + (yy // size)) % 2 == 0
        bg = np.empty((height, width, 3), dtype=np.uint8)
        bg[mask] = preset["colors"][0]
        bg[~mask] = preset["colors"][1]
        return bg
    if kind == "gradient":
        top = np.asarray(preset["colors"][0], dtype=np.float32)
        bottom = np.asarray(preset["colors"][1], dtype=np.float32)
        t = np.linspace(0.0, 1.0, max(height, 1), dtype=np.float32)[:, None, None]
        grad = top[None, None, :] * (1.0 - t) + bottom[None, None, :] * t
        return np.repeat(np.clip(grad, 0, 255).astype(np.uint8), width, axis=1)
    if kind == "custom_image" and custom_image_rgb is not None:
        return fit_cover_rgb(custom_image_rgb, width, height)
    color = custom_color if kind == "custom_color" else preset["colors"][0]
    bg = np.empty((height, width, 3), dtype=np.uint8)
    bg[:] = color
    return bg


def fit_cover_rgb(image_rgb: np.ndarray, width: int, height: int) -> np.ndarray:
    """Skala gambar RGB menutupi frame (crop tengah), tanpa OpenCV."""
    img = np.asarray(image_rgb)
    if img.ndim != 3 or img.shape[2] < 3:
        raise ValueError("Gambar background harus RGB.")
    img = img[:, :, :3].astype(np.uint8, copy=False)
    ih, iw = img.shape[:2]
    if iw == width and ih == height:
        return img.copy()
    scale = max(width / iw, height / ih)
    new_w = max(width, int(round(iw * scale)))
    new_h = max(height, int(round(ih * scale)))
    # Nearest-neighbour cukup untuk background inspeksi dan bebas dependensi;
    # UI menghaluskan gambar custom lewat QImage sebelum sampai ke sini bila
    # ukurannya jauh berbeda.
    ys = np.minimum((np.arange(new_h) / scale).astype(int), ih - 1)
    xs = np.minimum((np.arange(new_w) / scale).astype(int), iw - 1)
    resized = img[ys][:, xs]
    x0 = (new_w - width) // 2
    y0 = (new_h - height) // 2
    return resized[y0:y0 + height, x0:x0 + width].copy()


def composite_over_background(rgba: np.ndarray, background_rgb: np.ndarray) -> np.ndarray:
    """Composite RGBA (straight alpha) di atas background RGB."""
    frame = np.asarray(rgba)
    if frame.ndim != 3 or frame.shape[2] != 4:
        raise ValueError("Frame harus RGBA.")
    bg = np.asarray(background_rgb, dtype=np.float32)
    if bg.shape != frame.shape[:2] + (3,):
        bg = fit_cover_rgb(np.asarray(background_rgb, dtype=np.uint8),
                           frame.shape[1], frame.shape[0]).astype(np.float32)
    # Aritmetika integer uint16: jauh lebih ringan daripada float32 full-frame
    # saat player memutar 1080p60, hasilnya setara pembulatan terdekat.
    alpha = frame[:, :, 3:4].astype(np.uint16)
    fg = frame[:, :, :3].astype(np.uint16)
    bg16 = np.clip(bg, 0, 255).astype(np.uint16)
    out = (fg * alpha + bg16 * (255 - alpha) + 127) // 255
    return out.astype(np.uint8)


def alpha_mask_rgb(rgba: np.ndarray) -> np.ndarray:
    """Alpha sebagai grayscale RGB: putih = opaque, hitam = transparan."""
    alpha = np.asarray(rgba)[:, :, 3]
    return np.repeat(alpha[:, :, None], 3, axis=2)


def analyze_alpha(rgba: np.ndarray, has_alpha_stream: bool) -> AlphaStats:
    """Statistik alpha satu frame + verdict yang bisa dipertanggungjawabkan."""
    alpha = np.asarray(rgba)[:, :, 3]
    total = max(alpha.size, 1)
    transparent = float(np.count_nonzero(alpha <= 15) / total * 100.0)
    semi = float(np.count_nonzero((alpha > 15) & (alpha < 240)) / total * 100.0)
    opaque = float(np.count_nonzero(alpha >= 240) / total * 100.0)
    h, w = alpha.shape
    patch = max(1, min(24, min(h, w) // 8))
    corners = np.concatenate([
        alpha[:patch, :patch].ravel(), alpha[:patch, -patch:].ravel(),
        alpha[-patch:, :patch].ravel(), alpha[-patch:, -patch:].ravel(),
    ])
    corner_alpha = float(corners.mean()) if corners.size else 255.0

    if not has_alpha_stream and transparent < 0.05 and semi < 0.05:
        verdict = "Tidak ada alpha channel"
        detail = ("Pixel format video tidak membawa alpha. Background yang "
                  "terlihat adalah bagian dari gambar, bukan transparansi.")
        level = "bad"
    elif transparent < 0.05 and semi < 0.05:
        verdict = "Alpha ada, tapi background belum hilang"
        detail = ("Stream membawa alpha, tetapi frame ini praktis opaque "
                  "seluruhnya. Cek frame lain; bila semua begitu, export "
                  "belum menghasilkan transparansi.")
        level = "bad"
    elif corner_alpha <= 20 and transparent >= 5.0:
        verdict = "Background hilang bersih"
        detail = ("Sudut frame transparan dan area transparan terdeteksi "
                  "jelas. Ganti preset/checker untuk memeriksa halo tepi.")
        level = "good"
    elif transparent >= 1.0:
        verdict = "Sebagian transparan"
        detail = ("Ada area transparan, tetapi sudut/area background belum "
                  "sepenuhnya bersih. Periksa mask dan preset warna ekstrem.")
        level = "warn"
    else:
        verdict = "Transparansi sangat tipis"
        detail = ("Alpha kebanyakan semi-transparan. Ini biasanya halo, "
                  "feather berlebihan, atau background belum ter-key penuh.")
        level = "warn"

    return AlphaStats(
        transparent_pct=transparent, semi_pct=semi, opaque_pct=opaque,
        mean_alpha=float(alpha.mean()), min_alpha=int(alpha.min()),
        max_alpha=int(alpha.max()), corner_alpha=corner_alpha,
        verdict=verdict, verdict_detail=detail, level=level,
    )
