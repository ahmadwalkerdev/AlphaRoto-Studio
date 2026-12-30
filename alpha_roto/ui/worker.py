"""Worker thread batch processing + unduhan model (GUI tetap responsif)."""
from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from ..core.pipeline import CancelledError, process_video
from ..core.rvm import download_model
from ..core.settings import ProcessingSettings


class BatchWorker(QThread):
    log = Signal(str)
    file_progress = Signal(int, int, int, float)   # index, frame, total, eta
    file_done = Signal(int, str)                   # index, output path
    file_failed = Signal(int, str)                 # index, error
    finished_all = Signal(int, int)                # sukses, gagal

    def __init__(self, files: list[Path], settings: ProcessingSettings, parent=None):
        super().__init__(parent)
        self.files = files
        self.settings = settings
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        ok = fail = 0
        for i, path in enumerate(self.files):
            if self.cancel_event.is_set():
                self.log.emit("Batch dibatalkan sebelum file berikutnya.")
                break
            self.log.emit(f"--- [{i+1}/{len(self.files)}] {path.name} ---")
            try:
                result = process_video(
                    path, self.settings,
                    progress=lambda f, t, eta, i=i: self.file_progress.emit(i, f, t, eta),
                    log=self.log.emit,
                    cancel=self.cancel_event)
                ok += 1
                self.file_done.emit(i, str(result.output_path))
            except CancelledError:
                self.log.emit(f"Dibatalkan: {path.name} (output parsial dibersihkan)")
                self.file_failed.emit(i, "Dibatalkan")
                break
            except Exception as exc:
                fail += 1
                self.log.emit(f"ERROR {path.name}: {exc}")
                self.file_failed.emit(i, str(exc))
        self.finished_all.emit(ok, fail)


class DownloadWorker(QThread):
    log = Signal(str)
    progress = Signal(int, int)       # bytes selesai, total
    done = Signal(str)                # path model
    failed = Signal(str)

    def __init__(self, kind: str, parent=None):
        super().__init__(parent)
        self.kind = kind

    def run(self) -> None:
        try:
            path = download_model(self.kind,
                                  progress=lambda d, t: self.progress.emit(d, t),
                                  log=self.log.emit)
            self.done.emit(str(path))
        except Exception as exc:
            self.failed.emit(str(exc))


class UpdateWorker(QThread):
    """Cek manifest / unduh installer update tanpa membekukan GUI."""

    checked = Signal(object, str)       # UpdateManifest | None, error
    progress = Signal(int, int)         # bytes selesai, total
    downloaded = Signal(str, str)       # path installer, error

    def __init__(self, mode: str, manifest_url: str = "",
                 manifest=None, parent=None):
        super().__init__(parent)
        self.mode = mode                # "check" | "download"
        self.manifest_url = manifest_url
        self.manifest = manifest

    def run(self) -> None:
        from ..core.updater import download_installer, fetch_manifest

        if self.mode == "check":
            try:
                self.checked.emit(fetch_manifest(self.manifest_url), "")
            except Exception as exc:
                self.checked.emit(None, str(exc))
        else:
            try:
                path = download_installer(
                    self.manifest,
                    progress=lambda d, t: self.progress.emit(d, t))
                self.downloaded.emit(str(path), "")
            except Exception as exc:
                self.downloaded.emit("", str(exc))
