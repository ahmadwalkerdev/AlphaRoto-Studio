"""Chroma key, despill, penyesuaian tepi, stabilisasi temporal, hybrid matte.

Semua fungsi bekerja pada frame BGR uint8 (format OpenCV) dan alpha float32 0..1.
"""
from __future__ import annotations

import cv2
import numpy as np


def _smoothstep(edge0: float, edge1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - edge0) / max(edge1 - edge0, 1e-6), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _key_bgr_normalized(key_rgb: tuple[int, int, int]) -> np.ndarray:
    return np.array([key_rgb[2], key_rgb[1], key_rgb[0]],
                    dtype=np.float32) / 255.0


def _normalized_key_distance(frame_bgr: np.ndarray,
                             key_rgb: tuple[int, int, int]) -> np.ndarray:
    """Jarak RMS RGB ternormalisasi 0..1 dari setiap piksel ke warna key."""
    img = frame_bgr.astype(np.float32) / 255.0  # BGR
    diff = img - _key_bgr_normalized(key_rgb)
    return np.sqrt(np.mean(diff * diff, axis=2)).astype(np.float32)


def key_alpha(frame_bgr: np.ndarray, key_rgb: tuple[int, int, int],
              similarity: float = 0.10, smoothness: float = 0.12) -> np.ndarray:
    """Alpha dari jarak warna ke warna key.

    Jarak dihitung di ruang RGB ternormalisasi, diperkuat dominasi kanal key
    (mis. hijau jauh lebih kuat dari merah/biru) agar background solid bersih
    tanpa menggerogoti foreground yang warnanya sekadar mirip.
    """
    img = frame_bgr.astype(np.float32) / 255.0  # BGR
    key_bgr = _key_bgr_normalized(key_rgb)
    dist = _normalized_key_distance(frame_bgr, key_rgb)

    dom = int(np.argmax(key_bgr))  # kanal dominan key (0=B,1=G,2=R)
    others = [c for c in range(3) if c != dom]
    dominance = img[..., dom] - np.maximum(img[..., others[0]], img[..., others[1]])
    key_dominance = float(key_bgr[dom] - max(key_bgr[others[0]], key_bgr[others[1]]))
    if key_dominance > 0.15:
        # Piksel yang dominasinya mendekati key makin dianggap background.
        dom_factor = np.clip(dominance / key_dominance, 0.0, 1.0)
        dist = dist * (1.0 - 0.55 * dom_factor)

    alpha = _smoothstep(similarity, similarity + smoothness, dist)
    return alpha.astype(np.float32)


def despill(frame_bgr: np.ndarray, key_rgb: tuple[int, int, int],
            strength: float = 0.85) -> tuple[np.ndarray, np.ndarray]:
    """Tekan tumpahan warna key pada foreground.

    Mengembalikan (frame_bgr_baru, spill_map float32 0..1) — spill_map dipakai
    untuk overlay inspeksi. Kanal dominan key dibatasi mendekati kanal
    terkuat lainnya, sebanding `strength`.
    """
    if strength <= 0:
        return frame_bgr.copy(), np.zeros(frame_bgr.shape[:2], dtype=np.float32)
    img = frame_bgr.astype(np.float32)
    key_bgr = np.array([key_rgb[2], key_rgb[1], key_rgb[0]], dtype=np.float32)
    dom = int(np.argmax(key_bgr))
    others = [c for c in range(3) if c != dom]
    limit = np.maximum(img[..., others[0]], img[..., others[1]])
    excess = np.clip(img[..., dom] - limit, 0.0, None)
    img[..., dom] = img[..., dom] - excess * float(np.clip(strength, 0.0, 1.0))
    spill = np.clip(excess / 255.0, 0.0, 1.0).astype(np.float32)
    return np.clip(img, 0, 255).astype(np.uint8), spill


def adjust_edges(alpha: np.ndarray, edge_adjust: int = 0, feather_px: float = 1.0) -> np.ndarray:
    """Erode/dilate alpha lalu feather (blur Gaussian) untuk tepi halus."""
    a = np.clip(alpha, 0.0, 1.0).astype(np.float32)
    n = int(edge_adjust)
    if n != 0:
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        if n < 0:
            a = cv2.erode(a, kernel, iterations=-n)
        else:
            a = cv2.dilate(a, kernel, iterations=n)
    if feather_px and feather_px > 0:
        k = int(round(feather_px * 2)) * 2 + 1
        a = cv2.GaussianBlur(a, (k, k), sigmaX=float(feather_px))
    return np.clip(a, 0.0, 1.0).astype(np.float32)


class TemporalStabilizer:
    """Anti-flicker adaptif: haluskan perubahan alpha kecil antar-frame,
    tetapi ikuti perubahan besar (gerakan nyata) hampir tanpa lag."""

    def __init__(self, strength: float = 0.35):
        self.strength = float(np.clip(strength, 0.0, 0.9))
        self._prev: np.ndarray | None = None

    def reset(self) -> None:
        self._prev = None

    def __call__(self, alpha: np.ndarray) -> np.ndarray:
        a = np.clip(alpha, 0.0, 1.0).astype(np.float32)
        if self._prev is None or self._prev.shape != a.shape or self.strength <= 0:
            self._prev = a.copy()
            return a
        diff = np.abs(a - self._prev)
        # Bobot masa lalu besar saat diff kecil (flicker), kecil saat diff besar.
        w = self.strength * (1.0 - np.clip(diff * 4.0, 0.0, 1.0))
        out = a * (1.0 - w) + self._prev * w
        self._prev = out.copy()
        return np.clip(out, 0.0, 1.0).astype(np.float32)


def hybrid_alpha(ai_alpha: np.ndarray, key_alpha_map: np.ndarray) -> np.ndarray:
    """Gabungkan matte AI dengan key tanpa menggerogoti foreground/tepi tajam.

    Aturan:
    - Foreground yakin menurut AI (alpha > 0.9) dipertahankan utuh, sehingga
      elemen UI/teks tajam tidak dimakan key.
    - Background yakin menurut warna (key_alpha < 0.05) dan AI tidak yakin
      foreground dibersihkan mendekati 0 (menghapus halo/sisa background).
    - Zona ragu di antaranya dicampur halus mengikuti key_alpha.
    """
    ai = np.clip(ai_alpha, 0.0, 1.0).astype(np.float32)
    key = np.clip(key_alpha_map, 0.0, 1.0).astype(np.float32)
    cleanup = ai * (0.10 + 0.90 * key)          # pembersihan berbasis key
    # Bobot pembersihan: penuh saat AI ragu, nol saat AI yakin foreground.
    w = 1.0 - _smoothstep(0.55, 0.90, ai)
    out = ai * (1.0 - w) + cleanup * w
    return np.clip(out, 0.0, 1.0).astype(np.float32)


DETAIL_LEVELS = ("balanced", "strong")

# (saturasi awal, saturasi penuh, selisih value awal, selisih value penuh,
#  jarak key awal, jarak key penuh)
_DETAIL_THRESHOLDS = {
    # E/Seimbang: untuk key putih saturasi 0,14->0,30 ATAU value
    # 0,88->0,72, dikali jarak key 0,14->0,28.
    "balanced": (0.14, 0.30, 0.12, 0.28, 0.14, 0.28),
    # F/Kuat: untuk key putih saturasi 0,08->0,22 ATAU value
    # 0,94->0,80, dikali jarak key 0,09->0,22.
    "strong": (0.08, 0.22, 0.06, 0.20, 0.09, 0.22),
}


def detail_rescue_mask(frame_bgr: np.ndarray,
                       key_rgb: tuple[int, int, int],
                       level: str = "balanced") -> np.ndarray:
    """Mask 0..1 untuk detail yang layak diselamatkan jalur Chroma.

    Mask hanya membuka piksel yang cukup berbeda dari key dalam dua hal:
    (1) saturasi atau value HSV-nya berbeda nyata dari key, dan
    (2) jarak warna RGB ternormalisasinya cukup jauh dari key.

    Level ``balanced`` (E) adalah bawaan yang aman untuk panel
    semi-transparan. Level ``strong`` (F) membuka mask lebih awal untuk
    kabel/panel yang masih kurang utuh, dengan risiko panel semi-transparan
    menjadi lebih opaque. Untuk key berwarna, selisih absolut
    saturasi/value terhadap key dipakai agar detail gelap/berwarna tetap
    bisa lolos tanpa membuka piksel pucat yang nyaris sama dengan key.
    Blur Gaussian sigma 0,7 menghaluskan batas mask antar-piksel.
    """
    hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV).astype(np.float32)
    saturation = hsv[..., 1] / 255.0
    value = hsv[..., 2] / 255.0

    key_pixel = np.array([[[key_rgb[2], key_rgb[1], key_rgb[0]]]],
                         dtype=np.uint8)
    key_hsv = cv2.cvtColor(key_pixel, cv2.COLOR_BGR2HSV)[0, 0].astype(np.float32)
    key_saturation = float(key_hsv[1] / 255.0)
    key_value = float(key_hsv[2] / 255.0)

    sat0, sat1, val0, val1, dist0, dist1 = _DETAIL_THRESHOLDS.get(
        level, _DETAIL_THRESHOLDS["balanced"])
    saturation_gate = _smoothstep(
        sat0, sat1, np.abs(saturation - key_saturation))
    value_gate = _smoothstep(val0, val1, np.abs(value - key_value))
    distance_gate = _smoothstep(
        dist0, dist1, _normalized_key_distance(frame_bgr, key_rgb))

    mask = np.maximum(saturation_gate, value_gate) * distance_gate
    mask = cv2.GaussianBlur(mask.astype(np.float32), (0, 0), sigmaX=0.7)
    return np.clip(mask, 0.0, 1.0).astype(np.float32)


def detail_rescue_alpha(frame_bgr: np.ndarray,
                        base_alpha: np.ndarray,
                        detail_alpha: np.ndarray,
                        key_rgb: tuple[int, int, int],
                        strength: float = 0.92,
                        level: str = "balanced") -> np.ndarray:
    """Gabungkan alpha Hybrid (base) dengan rescue Chroma untuk detail.

    Jalur detail hanya boleh *menambah* alpha, tidak pernah mengurangi:
    ``final = max(base, detail * mask * strength)`` dan rescue hanya aktif
    bila alpha Chroma detail > 0,35. Karena itu foreground yang sudah yakin
    menurut Hybrid (mis. kaus putih) tidak bisa dibolongi jalur Chroma,
    sedangkan kabel/panel berwarna atau gelap yang terlewat AI dapat
    diselamatkan selama lolos mask detail.
    """
    base = np.clip(base_alpha, 0.0, 1.0).astype(np.float32)
    detail = np.clip(detail_alpha, 0.0, 1.0).astype(np.float32)
    if base.shape != detail.shape or base.shape != frame_bgr.shape[:2]:
        raise ValueError("Ukuran frame, alpha base, dan alpha detail harus sama")
    mask = detail_rescue_mask(frame_bgr, key_rgb, level)
    rescue = np.where(
        detail > 0.35,
        detail * mask * float(np.clip(strength, 0.0, 1.0)),
        0.0).astype(np.float32)
    return np.maximum(base, rescue).astype(np.float32)


def compose_rgba(frame_bgr: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """BGR uint8 + alpha float -> RGBA uint8 (premultiplied TIDAK dilakukan)."""
    rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
    a = (np.clip(alpha, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    return np.dstack([rgb, a])


def checkerboard(width: int, height: int, cell: int = 16) -> np.ndarray:
    """Papan catur abu untuk preview transparansi (RGB uint8)."""
    yy, xx = np.mgrid[0:height, 0:width]
    board = ((xx // cell) + (yy // cell)) % 2
    img = np.where(board[..., None] == 0, 200, 120).astype(np.uint8)
    return np.repeat(img, 3, axis=2)


def over_checkerboard(rgba: np.ndarray, cell: int = 16) -> np.ndarray:
    h, w = rgba.shape[:2]
    bg = checkerboard(w, h, cell).astype(np.float32)
    a = rgba[..., 3:4].astype(np.float32) / 255.0
    out = rgba[..., :3].astype(np.float32) * a + bg * (1.0 - a)
    return np.clip(out, 0, 255).astype(np.uint8)
