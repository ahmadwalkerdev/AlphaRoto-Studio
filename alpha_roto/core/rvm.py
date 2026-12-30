"""Robust Video Matting (RVM) ONNX: unduh model eksplisit + runner recurrent.

Model resmi: https://github.com/PeterL1n/RobustVideoMatting/releases (v1.0.0)
RVM adalah human matting — terbaik untuk orang; objek/UI umum tidak dijamin.
"""
from __future__ import annotations

import hashlib
import urllib.request
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from .settings import models_dir

MODEL_URLS = {
    "fp16": "https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/rvm_mobilenetv3_fp16.onnx",
    "fp32": "https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/rvm_mobilenetv3_fp32.onnx",
}
# MD5 terverifikasi untuk FP16; FP32 sengaja tidak dikarang checksum-nya.
MODEL_MD5 = {"fp16": "f8c8ae3ed12f3d6ba09211b58a406a28"}
MODEL_FILES = {"fp16": "rvm_mobilenetv3_fp16.onnx", "fp32": "rvm_mobilenetv3_fp32.onnx"}


def default_model_path(kind: str = "fp16") -> Path:
    return models_dir() / MODEL_FILES[kind]


def find_existing_model(preferred: str = "") -> Path | None:
    if preferred and Path(preferred).exists():
        return Path(preferred)
    for kind in ("fp16", "fp32"):
        p = default_model_path(kind)
        if p.exists():
            return p
    return None


def md5_of(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def download_model(kind: str = "fp16",
                   progress: Callable[[int, int], None] | None = None,
                   log: Callable[[str], None] | None = None) -> Path:
    """Unduh model resmi dengan progres; verifikasi MD5 FP16. Error diteruskan."""
    if kind not in MODEL_URLS:
        raise ValueError(f"Jenis model tidak dikenal: {kind}")
    dest = default_model_path(kind)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".onnx.part")
    url = MODEL_URLS[kind]
    if log:
        log(f"Mengunduh model RVM {kind.upper()} dari {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "AlphaRotoStudio/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp, open(tmp, "wb") as out:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = resp.read(1024 * 256)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    expected = MODEL_MD5.get(kind)
    if expected:
        actual = md5_of(tmp)
        if actual != expected:
            tmp.unlink(missing_ok=True)
            raise ValueError(
                f"MD5 model {kind} tidak cocok (dapat {actual}, seharusnya {expected}). "
                "File dibuang; coba unduh ulang.")
        if log:
            log(f"MD5 model {kind.upper()} terverifikasi: {actual}")
    tmp.replace(dest)
    if log:
        log(f"Model tersimpan: {dest} ({dest.stat().st_size/1e6:.1f} MB)")
    return dest


def auto_downsample(width: int, height: int) -> float:
    mp = width * height / 1_000_000.0
    if mp <= 0.6:
        return 1.0
    if mp <= 1.1:
        return 0.5
    if mp <= 2.6:
        return 0.25
    return 0.125


class RVMRunner:
    """Inferensi RVM dengan recurrent states diteruskan antar-frame."""

    def __init__(self, model_path: str | Path, provider: str = "auto",
                 log: Callable[[str], None] | None = None):
        import onnxruntime as ort

        self.log = log or (lambda _m: None)
        p = Path(model_path)
        if not p.exists():
            raise FileNotFoundError(
                f"Model RVM tidak ditemukan: {p}. Unduh lewat tombol di aplikasi "
                "atau pilih file .onnx manual.")
        available = ort.get_available_providers()
        self.log(f"ONNX Runtime provider tersedia: {', '.join(available)}")
        want_cuda = provider in ("auto", "cuda")
        providers: list = []
        if want_cuda and "CUDAExecutionProvider" in available:
            providers.append(("CUDAExecutionProvider", {"device_id": 0}))
        elif want_cuda and provider == "cuda":
            self.log("PERINGATAN: CUDA diminta tetapi CUDAExecutionProvider tidak "
                     "tersedia (pasang onnxruntime-gpu + driver/CUDA/cuDNN). "
                     "Fallback ke CPU.")
        providers.append("CPUExecutionProvider")

        opts = ort.SessionOptions()
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        try:
            self.session = ort.InferenceSession(str(p), sess_options=opts,
                                                providers=providers)
        except Exception as exc:
            if len(providers) > 1:
                self.log(f"PERINGATAN: sesi CUDA gagal ({exc}). Fallback ke CPU.")
                self.session = ort.InferenceSession(str(p), sess_options=opts,
                                                    providers=["CPUExecutionProvider"])
            else:
                raise
        active = self.session.get_providers()
        self.provider = active[0] if active else "CPUExecutionProvider"
        self.log(f"Model RVM aktif: {p.name} via {self.provider}")
        if "fp16" in p.name.lower() and self.provider == "CPUExecutionProvider":
            self.log("Catatan: model FP16 di CPU bisa lambat; model FP32 "
                     "direkomendasikan untuk CPU.")
        inp = self.session.get_inputs()[0]
        self._fp16 = "float16" in str(inp.type)
        self.reset()

    def reset(self) -> None:
        self._states: list[np.ndarray | None] = [None, None, None, None]

    def process(self, frame_bgr: np.ndarray, downsample: float = 0.0) -> np.ndarray:
        """Satu frame BGR uint8 -> alpha float32 0..1 (ukuran sama)."""
        h, w = frame_bgr.shape[:2]
        ratio = downsample if downsample > 0 else auto_downsample(w, h)
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        src = np.transpose(rgb, (2, 0, 1))[None]
        dtype = np.float16 if self._fp16 else np.float32
        feeds: dict[str, np.ndarray] = {"src": src.astype(dtype)}
        for i in range(4):
            state = self._states[i]
            if state is None:
                state = np.zeros((1, 1, 1, 1), dtype=dtype)
            feeds[f"r{i+1}i"] = state.astype(dtype)
        feeds["downsample_ratio"] = np.array([ratio], dtype=dtype)
        outputs = self.session.run(None, feeds)
        # Urutan output RVM: fgr, pha, r1o, r2o, r3o, r4o
        pha = outputs[1]
        self._states = [np.asarray(o) for o in outputs[2:6]]
        alpha = np.asarray(pha, dtype=np.float32)[0, 0]
        if alpha.shape != (h, w):
            alpha = cv2.resize(alpha, (w, h), interpolation=cv2.INTER_LINEAR)
        return np.clip(alpha, 0.0, 1.0).astype(np.float32)
