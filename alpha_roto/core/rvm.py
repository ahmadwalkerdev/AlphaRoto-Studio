"""Robust Video Matting (RVM) ONNX: unduh model eksplisit + runner recurrent.

Model resmi: https://github.com/PeterL1n/RobustVideoMatting/releases (v1.0.0)
RVM adalah human matting — terbaik untuk orang; objek/UI umum tidak dijamin.
"""
from __future__ import annotations

import hashlib
import os
import sys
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


_ONNX_TYPE_TO_NUMPY = {
    "tensor(float16)": np.float16,
    "tensor(float)": np.float32,
    "tensor(double)": np.float64,
    "tensor(int64)": np.int64,
    "tensor(int32)": np.int32,
}


def onnx_input_dtype(type_name: str) -> np.dtype:
    """Petakan tipe input ONNX Runtime ke dtype NumPy yang persis.

    Model RVM FP16 resmi tidak seragam: src/r1i..r4i float16, tetapi
    downsample_ratio float32. Karena itu dtype tidak boleh ditebak dari
    nama model atau input pertama saja.
    """
    try:
        return np.dtype(_ONNX_TYPE_TO_NUMPY[str(type_name).strip()])
    except KeyError as exc:
        raise ValueError(f"Tipe input ONNX tidak didukung: {type_name}") from exc


def build_rvm_feeds(frame_bgr: np.ndarray, states: list[np.ndarray | None],
                    ratio: float, input_types: dict[str, str]) -> dict[str, np.ndarray]:
    """Bangun feed RVM dengan dtype mengikuti metadata tiap input sesi."""
    rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
    src = np.transpose(rgb, (2, 0, 1))[None]
    feeds: dict[str, np.ndarray] = {
        "src": src.astype(onnx_input_dtype(input_types["src"]), copy=False)
    }
    for i in range(4):
        name = f"r{i + 1}i"
        dtype = onnx_input_dtype(input_types[name])
        state = states[i]
        if state is None:
            state = np.zeros((1, 1, 1, 1), dtype=dtype)
        feeds[name] = np.asarray(state).astype(dtype, copy=False)
    feeds["downsample_ratio"] = np.array(
        [ratio], dtype=onnx_input_dtype(input_types["downsample_ratio"]))
    return feeds


def _preload_cuda_dlls(ort, log: Callable[[str], None]) -> None:
    """Muat DLL CUDA/cuDNN paket NVIDIA/bundel PyInstaller bila tersedia.

    Di payload onedir, DLL NVIDIA ditaruh spec di onnxruntime/capi. Di
    venv, paket nvidia-*-cu12 menaruhnya di site-packages/nvidia/*/bin.
    preload_dlls(directory="") adalah jalur resmi ORT untuk paket NVIDIA;
    add_dll_directory membantu layout frozen. Kegagalan dicatat, bukan
    disembunyikan, lalu pembuatan sesi tetap dicoba agar fallback CPU jelas.
    """
    if os.name == "nt" and hasattr(os, "add_dll_directory"):
        roots = []
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            roots.append(Path(meipass))
        roots.extend(Path(p) for p in sys.path if p)
        seen: set[Path] = set()
        for root in roots:
            for dll_dir in (root / "onnxruntime" / "capi",
                            *sorted((root / "nvidia").glob("*/bin"))):
                try:
                    dll_dir = dll_dir.resolve()
                except OSError:
                    continue
                if dll_dir.is_dir() and dll_dir not in seen:
                    seen.add(dll_dir)
                    try:
                        os.add_dll_directory(str(dll_dir))
                    except OSError as exc:
                        log(f"PERINGATAN: gagal mendaftarkan folder DLL {dll_dir}: {exc}")
    preload = getattr(ort, "preload_dlls", None)
    if callable(preload):
        try:
            preload(directory="")
        except Exception as exc:
            log(f"PERINGATAN: preload DLL CUDA/cuDNN gagal: {exc}")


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
        self.log(f"ONNX Runtime {getattr(ort, '__version__', '?')} provider tersedia: "
                 f"{', '.join(available)}")
        want_cuda = provider in ("auto", "cuda")
        if want_cuda:
            _preload_cuda_dlls(ort, self.log)
        providers: list = []
        if want_cuda and "CUDAExecutionProvider" in available:
            providers.append(("CUDAExecutionProvider", {"device_id": 0}))
        elif want_cuda:
            self.log("PERINGATAN: CUDA diminta/auto tetapi CUDAExecutionProvider "
                     "tidak tersedia di paket ONNX Runtime ini. Fallback ke CPU.")
        providers.append("CPUExecutionProvider")
        requested = [p[0] if isinstance(p, tuple) else p for p in providers]
        self.log(f"Provider diminta ({provider}): {', '.join(requested)}")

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
        self.log(f"Provider aktif sesi: {', '.join(active) if active else '-'}")
        self.log(f"Model RVM aktif: {p.name} via {self.provider}")
        if want_cuda and self.provider != "CUDAExecutionProvider":
            self.log("PERINGATAN: CUDA diminta/auto tetapi sesi aktif bukan CUDA; "
                     "fallback CPU. Penyebab umum: DLL CUDA 12/cuDNN 9 tidak "
                     "terbundel/termuat atau driver NVIDIA belum cukup baru. "
                     "Provider tersedia saja bukan bukti CUDA aktif.")
        if "fp16" in p.name.lower() and self.provider == "CPUExecutionProvider":
            self.log("Catatan: model FP16 di CPU bisa lambat; model FP32 "
                     "direkomendasikan untuk CPU.")
        self._input_types = {inp.name: str(inp.type)
                             for inp in self.session.get_inputs()}
        self.log("Tipe input RVM: " + ", ".join(
            f"{name}={type_name}" for name, type_name in self._input_types.items()))
        self.reset()

    def reset(self) -> None:
        self._states: list[np.ndarray | None] = [None, None, None, None]

    def process(self, frame_bgr: np.ndarray, downsample: float = 0.0) -> np.ndarray:
        """Satu frame BGR uint8 -> alpha float32 0..1 (ukuran sama)."""
        h, w = frame_bgr.shape[:2]
        ratio = downsample if downsample > 0 else auto_downsample(w, h)
        feeds = build_rvm_feeds(frame_bgr, self._states, ratio,
                                self._input_types)
        outputs = self.session.run(None, feeds)
        # Urutan output RVM: fgr, pha, r1o, r2o, r3o, r4o
        pha = outputs[1]
        self._states = [np.asarray(o) for o in outputs[2:6]]
        alpha = np.asarray(pha, dtype=np.float32)[0, 0]
        if alpha.shape != (h, w):
            alpha = cv2.resize(alpha, (w, h), interpolation=cv2.INTER_LINEAR)
        return np.clip(alpha, 0.0, 1.0).astype(np.float32)
