"""Jendela utama AlphaRoto Studio (PySide6, Bahasa Indonesia)."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QApplication, QCheckBox, QColorDialog, QComboBox,
                               QFileDialog, QFormLayout, QHBoxLayout, QLabel,
                               QInputDialog, QLineEdit, QMainWindow, QMessageBox,
                               QPlainTextEdit, QProgressBar, QProgressDialog,
                               QPushButton, QScrollArea, QSlider,
                               QSpinBox, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from .. import __app_name__, __version__
from ..core import chroma
from ..core.ffmpeg_tools import ffmpeg_version, find_ffmpeg
from ..core.pipeline import matte_frame_with_ai_alpha
from ..core.rvm import RVMRunner, find_existing_model
from ..core.settings import (ProcessingSettings,
                             apply_white_avatar_cable_preset, hex_to_rgb,
                             load_preset, rgb_to_hex, save_preset)
from ..core.updater import (UpdateConfig, is_newer_version, launch_installer,
                            load_update_config, parse_update_input,
                            save_update_config)
from ..core.video import (VideoInfo, collect_videos, estimate_seconds,
                          format_duration, probe_video)
from .alpha_player_window import AlphaPlayerWindow
from .preview import PreviewWidget
from .theme import STYLESHEET
from .worker import BatchWorker, DownloadWorker, UpdateWorker

MODE_LABELS = {"chroma": "Color / Chroma Key + Despill",
               "ai": "AI Auto Rotoscope (RVM Matting)",
               "hybrid": "Hybrid Matte + Key (anti-flicker)"}
FORMAT_LABELS = {"webm": "WebM VP9 alpha (yuva420p)",
                 "mov": "MOV ProRes 4444 alpha (yuva444p10le)",
                 "png": "PNG Sequence RGBA"}
PREVIEW_LABELS = ["Checkerboard (transparansi)", "Original", "Alpha Mask",
                  "Despill Overlay"]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{__app_name__} {__version__}")
        self.resize(1280, 820)
        self.setAcceptDrops(True)
        self.settings = load_preset()
        self.queue: list[dict] = []          # {path, info, status}
        self.worker: BatchWorker | None = None
        self.downloader: DownloadWorker | None = None
        self._preview_runner: RVMRunner | None = None
        self._preview_frame: np.ndarray | None = None  # BGR
        self._player_window: AlphaPlayerWindow | None = None
        self._update_worker: UpdateWorker | None = None
        self._update_manifest = None
        self._update_progress: QProgressDialog | None = None
        self._update_manual = False
        self._building = True

        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(14)
        root.addLayout(self._build_left(), stretch=1)
        root.addWidget(self._build_right())
        self.setCentralWidget(central)

        self._apply_settings_to_ui()
        self._building = False
        self._refresh_model_status()
        ffmpeg = find_ffmpeg()
        self.log(f"{__app_name__} {__version__} siap.")
        self.log(f"FFmpeg: {ffmpeg_version(ffmpeg) if ffmpeg else 'TIDAK DITEMUKAN — pasang imageio-ffmpeg atau ffmpeg.exe'}")
        self.log("Seret video/folder ke jendela, atau klik Tambah Video / Tambah Folder.")

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(600)
        self._save_timer.timeout.connect(self._autosave)
        # Cek update otomatis memakai manifest GitHub resmi sebagai bawaan,
        # kecuali pengguna mengganti URL-nya. Kegagalan jaringan saat
        # startup cukup dicatat di log.
        config = load_update_config()
        if config.auto_check and config.effective_manifest_url():
            QTimer.singleShot(2500, lambda: self._check_update(manual=False))

    # ------------------------------------------------------------------ UI
    def _build_left(self) -> QVBoxLayout:
        lay = QVBoxLayout()
        lay.setSpacing(10)
        title = QLabel(__app_name__)
        title.setObjectName("title")
        sub = QLabel("Auto-rotoscoping & hapus background — output alpha channel asli "
                     "(WebM VP9 / ProRes 4444 / PNG RGBA)")
        sub.setObjectName("subtitle")
        lay.addWidget(title)
        lay.addWidget(sub)

        row = QHBoxLayout()
        self.btn_add_files = QPushButton("Tambah Video…")
        self.btn_add_folder = QPushButton("Tambah Folder…")
        self.btn_remove = QPushButton("Hapus Terpilih")
        self.btn_clear = QPushButton("Bersihkan Antrean")
        self.chk_recursive = QCheckBox("Folder rekursif")
        self.btn_add_files.clicked.connect(self._add_files_dialog)
        self.btn_add_folder.clicked.connect(self._add_folder_dialog)
        self.btn_remove.clicked.connect(self._remove_selected)
        self.btn_clear.clicked.connect(self._clear_queue)
        for w in (self.btn_add_files, self.btn_add_folder, self.btn_remove,
                  self.btn_clear, self.chk_recursive):
            row.addWidget(w)
        row.addStretch()
        self.btn_player = QPushButton("Alpha MOV Player…")
        self.btn_player.setToolTip(
            "Putar MOV/WebM alpha di atas checker/preset background untuk "
            "menguji background sudah hilang atau belum")
        self.btn_player.clicked.connect(self._open_alpha_player)
        row.addWidget(self.btn_player)
        self.btn_update = QPushButton("Cek Update")
        self.btn_update.setToolTip(
            "Cek versi baru, unduh installer resmi, verifikasi SHA-256, "
            "lalu instal dari dalam aplikasi")
        self.btn_update.clicked.connect(lambda: self._check_update(manual=True))
        row.addWidget(self.btn_update)
        lay.addLayout(row)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["File", "Resolusi", "FPS", "Durasi", "Estimasi*", "Status"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setMaximumHeight(170)
        self.table.itemSelectionChanged.connect(self._on_queue_selected)
        lay.addWidget(self.table)
        hint = QLabel("*Estimasi awal kasar; ETA nyata tampil saat proses berjalan.")
        hint.setObjectName("hint")
        lay.addWidget(hint)

        prow = QHBoxLayout()
        prow.addWidget(QLabel("Preview:"))
        self.cmb_preview = QComboBox()
        self.cmb_preview.addItems(PREVIEW_LABELS)
        self.cmb_preview.currentIndexChanged.connect(lambda _i: self._refresh_preview())
        prow.addWidget(self.cmb_preview)
        self.chk_split = QCheckBox("Split-view")
        self.chk_split.toggled.connect(self._on_split_changed)
        prow.addWidget(self.chk_split)
        self.sld_split = QSlider(Qt.Orientation.Horizontal)
        self.sld_split.setRange(0, 100)
        self.sld_split.setValue(50)
        self.sld_split.valueChanged.connect(self._on_split_changed)
        prow.addWidget(self.sld_split, stretch=1)
        self.btn_ai_preview = QPushButton("Proses Preview AI")
        self.btn_ai_preview.setToolTip("Jalankan RVM pada frame preview (mode AI/Hybrid)")
        self.btn_ai_preview.clicked.connect(lambda: self._refresh_preview(force_ai=True))
        prow.addWidget(self.btn_ai_preview)
        lay.addLayout(prow)

        self.preview = PreviewWidget()
        self.preview.color_picked.connect(self._on_color_picked)
        lay.addWidget(self.preview, stretch=1)

        frow = QHBoxLayout()
        frow.addWidget(QLabel("Frame:"))
        self.sld_frame = QSlider(Qt.Orientation.Horizontal)
        self.sld_frame.setRange(0, 0)
        self.sld_frame.valueChanged.connect(lambda _v: self._load_preview_frame())
        frow.addWidget(self.sld_frame, stretch=1)
        self.lbl_frame = QLabel("-")
        frow.addWidget(self.lbl_frame)
        lay.addLayout(frow)

        self.bar_file = QProgressBar()
        self.bar_file.setFormat("File: %p%")
        self.bar_all = QProgressBar()
        self.bar_all.setFormat("Batch: %p%")
        lay.addWidget(self.bar_file)
        lay.addWidget(self.bar_all)

        brow = QHBoxLayout()
        self.btn_start = QPushButton("Mulai Proses")
        self.btn_start.setObjectName("primary")
        self.btn_start.clicked.connect(self._start_batch)
        self.btn_cancel = QPushButton("Batalkan")
        self.btn_cancel.setObjectName("danger")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self._cancel_batch)
        self.lbl_eta = QLabel("")
        brow.addWidget(self.btn_start)
        brow.addWidget(self.btn_cancel)
        brow.addWidget(self.lbl_eta)
        brow.addStretch()
        lay.addLayout(brow)

        lrow = QHBoxLayout()
        lrow.addWidget(QLabel("Log"))
        btn_copy = QPushButton("Copy Log")
        btn_copy.clicked.connect(
            lambda: QApplication.clipboard().setText(self.txt_log.toPlainText()))
        btn_save_log = QPushButton("Simpan Log…")
        btn_save_log.clicked.connect(self._save_log)
        lrow.addStretch()
        lrow.addWidget(btn_copy)
        lrow.addWidget(btn_save_log)
        lay.addLayout(lrow)
        self.txt_log = QPlainTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setMaximumHeight(150)
        lay.addWidget(self.txt_log)
        return lay

    def _slider_row(self, label: str, lo: int, hi: int, tip: str = ""):
        row = QHBoxLayout()
        row.addWidget(QLabel(label))
        sld = QSlider(Qt.Orientation.Horizontal)
        sld.setRange(lo, hi)
        if tip:
            sld.setToolTip(tip)
        val = QLabel("-")
        val.setMinimumWidth(44)
        row.addWidget(sld, stretch=1)
        row.addWidget(val)
        return row, sld, val

    # ---------------------------------------------------------------- update
    def _prompt_update_input(self, config: UpdateConfig) -> str | None:
        saved = config.effective_manifest_url()
        label = (
            "Tempel salah satu:\n"
            "• URL manifest HTTPS update.json (disimpan untuk cek otomatis), atau\n"
            "• Kode update sementara ALPHAROTO-UPDATE-v1:... dari Direktur/Sky "
            "(sekali pakai, tidak disimpan), atau\n"
            "• JSON manifest mentah (sekali pakai, tidak disimpan).")
        if saved:
            label += f"\n\nURL tersimpan saat ini:\n{saved}"
        text, ok = QInputDialog.getMultiLineText(
            self, "Update AlphaRoto Studio", label, saved)
        if not ok or not text.strip():
            return None
        return text.strip()

    def _check_update(self, manual: bool = True) -> None:
        if self._update_worker is not None:
            return
        config = load_update_config()
        manifest_url = config.effective_manifest_url()
        if not manual:
            # Cek otomatis hanya memakai URL manifest tetap. Kode/JSON
            # sementara tidak pernah disimpan, jadi tidak dicek berulang.
            if not manifest_url:
                return
        else:
            if manifest_url:
                box = QMessageBox(self)
                box.setWindowTitle("Update AlphaRoto Studio")
                box.setIcon(QMessageBox.Icon.Question)
                box.setText(
                    "Cek update dari URL manifest tersimpan, atau tempel "
                    "kode update sementara dari Direktur/Sky?")
                box.setInformativeText(manifest_url)
                btn_saved = box.addButton(
                    "Cek URL Tersimpan", QMessageBox.ButtonRole.AcceptRole)
                btn_paste = box.addButton(
                    "Tempel Kode/URL Lain", QMessageBox.ButtonRole.ActionRole)
                box.addButton("Batal", QMessageBox.ButtonRole.RejectRole)
                box.exec()
                if box.clickedButton() is btn_paste:
                    manifest_url = ""
                elif box.clickedButton() is not btn_saved:
                    return
            if not manifest_url:
                pasted = self._prompt_update_input(config)
                if pasted is None:
                    return
                try:
                    parsed = parse_update_input(pasted)
                except ValueError as exc:
                    QMessageBox.warning(self, "Update tidak valid", str(exc))
                    self.log(f"Cek update gagal: {exc}")
                    return
                if parsed.kind in {"code", "json"}:
                    # Sekali pakai: langsung tawarkan update dari manifest
                    # yang sudah tervalidasi, tanpa menyimpan kode/JSON dan
                    # tanpa mengubah URL manifest tetap yang mungkin ada.
                    self._update_manual = True
                    self._on_update_checked(parsed.manifest, "")
                    return
                config = UpdateConfig(manifest_url=parsed.manifest_url,
                                      auto_check=config.auto_check)
                save_update_config(config)
                manifest_url = config.effective_manifest_url()
        self._update_manual = manual
        self.btn_update.setEnabled(False)
        self.btn_update.setText("Mengecek…")
        worker = UpdateWorker("check", manifest_url=manifest_url, parent=self)
        worker.checked.connect(self._on_update_checked)
        self._update_worker = worker
        worker.start()

    def _on_update_checked(self, manifest, error: str) -> None:
        self._update_worker = None
        self.btn_update.setEnabled(True)
        self.btn_update.setText("Cek Update")
        if error or manifest is None:
            self.log(f"Cek update gagal: {error or 'manifest kosong'}")
            if self._update_manual:
                QMessageBox.warning(self, "Cek update gagal",
                                    error or "Manifest update kosong.")
            return
        try:
            newer = is_newer_version(manifest.version, __version__)
        except ValueError as exc:
            self.log(f"Cek update gagal: {exc}")
            if self._update_manual:
                QMessageBox.warning(self, "Cek update gagal", str(exc))
            return
        if not newer:
            self.log(f"AlphaRoto Studio {__version__} sudah versi terbaru "
                     f"(manifest: {manifest.version}).")
            if self._update_manual:
                QMessageBox.information(
                    self, "Sudah terbaru",
                    f"AlphaRoto Studio {__version__} sudah versi terbaru.")
            return
        self._update_manifest = manifest
        size_mb = manifest.size / (1024 * 1024) if manifest.size else 0
        text = (f"Versi baru {manifest.version} tersedia "
                f"(sekarang {__version__}).")
        if size_mb:
            text += f"\nUkuran installer: {size_mb:.1f} MB."
        if manifest.notes:
            text += f"\n\n{manifest.notes}"
        if getattr(manifest, "expires_at", ""):
            text += f"\n\nKode/link update berlaku sampai: {manifest.expires_at}"
        text += ("\n\nInstaller akan diunduh, SHA-256-nya diverifikasi, "
                 "lalu aplikasi ditutup sebentar untuk instal update dan "
                 "dibuka lagi otomatis. Preset dan model AI tetap aman.")
        box = QMessageBox(self)
        box.setWindowTitle("Update AlphaRoto Studio")
        box.setIcon(QMessageBox.Icon.Information)
        box.setText(text)
        btn_install = box.addButton("Download & Install",
                                    QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Nanti", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is btn_install:
            self._download_update()

    def _download_update(self) -> None:
        manifest = self._update_manifest
        if manifest is None or self._update_worker is not None:
            return
        if self.worker is not None:
            QMessageBox.warning(
                self, "Proses masih berjalan",
                "Tunggu batch selesai atau batalkan dulu sebelum update, "
                "agar hasil proses tidak terputus.")
            return
        progress = QProgressDialog(
            f"Mengunduh AlphaRoto Studio {manifest.version}…",
            None, 0, 100, self)
        progress.setWindowTitle("Update AlphaRoto Studio")
        progress.setCancelButton(None)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        progress.show()
        self._update_progress = progress
        worker = UpdateWorker("download", manifest=manifest, parent=self)
        worker.progress.connect(self._on_update_progress)
        worker.downloaded.connect(self._on_update_downloaded)
        self._update_worker = worker
        worker.start()

    def _on_update_progress(self, done: int, total: int) -> None:
        if self._update_progress is None:
            return
        if total > 0:
            self._update_progress.setValue(min(100, int(done * 100 / total)))
            self._update_progress.setLabelText(
                f"Mengunduh update… {done / 1048576:.1f} / "
                f"{total / 1048576:.1f} MB")
        else:
            self._update_progress.setRange(0, 0)

    def _on_update_downloaded(self, path: str, error: str) -> None:
        self._update_worker = None
        if self._update_progress is not None:
            self._update_progress.close()
            self._update_progress = None
        if error or not path:
            self.log(f"Unduh update gagal: {error}")
            QMessageBox.critical(self, "Update gagal", error or "Unduhan kosong.")
            return
        try:
            launch_installer(path)
        except Exception as exc:
            QMessageBox.critical(
                self, "Installer tidak bisa dijalankan",
                f"{exc}\n\nInstaller tersimpan di:\n{path}")
            return
        self.log("Installer update dijalankan; aplikasi ditutup untuk "
                 "instal dan akan dibuka lagi otomatis.")
        QTimer.singleShot(600, QApplication.instance().quit)

    def _open_alpha_player(self) -> None:
        if self._player_window is None:
            self._player_window = AlphaPlayerWindow(parent=self)
        self._player_window.show()
        self._player_window.raise_()
        self._player_window.activateWindow()

    def _build_right(self) -> QWidget:
        panel = QWidget()
        panel.setObjectName("panel")
        panel.setFixedWidth(350)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)

        def section(text):
            lbl = QLabel(text)
            lbl.setObjectName("section")
            lay.addWidget(lbl)
            return lbl

        section("Mode Pemrosesan")
        self.cmb_mode = QComboBox()
        for key, label in MODE_LABELS.items():
            self.cmb_mode.addItem(label, key)
        self.cmb_mode.currentIndexChanged.connect(self._on_settings_changed)
        lay.addWidget(self.cmb_mode)
        note = QLabel("RVM adalah human matting (terbaik untuk orang). Untuk UI/objek "
                      "dengan background solid, pakai Chroma atau Hybrid.")
        note.setObjectName("hint")
        note.setWordWrap(True)
        lay.addWidget(note)

        section("Chroma Key + Despill")
        crow = QHBoxLayout()
        self.btn_color = QPushButton("Warna Key")
        self.btn_color.clicked.connect(self._pick_color_dialog)
        self.txt_hex = QLineEdit()
        self.txt_hex.setMaxLength(7)
        self.txt_hex.editingFinished.connect(self._on_hex_edited)
        self.btn_eyedropper = QPushButton("Eyedropper")
        self.btn_eyedropper.setCheckable(True)
        self.btn_eyedropper.toggled.connect(self._on_eyedropper)
        crow.addWidget(self.btn_color)
        crow.addWidget(self.txt_hex)
        crow.addWidget(self.btn_eyedropper)
        lay.addLayout(crow)

        self._sliders = {}
        for key, label, lo, hi, tip in [
                ("similarity", "Similarity/tolerance", 0, 90, "Makin besar makin banyak warna dianggap background"),
                ("smoothness", "Smoothness/feather warna", 1, 90, "Lebar transisi alpha di tepi warna"),
                ("despill", "Despill", 0, 100, "Tekan tumpahan warna key pada foreground"),
                ("feather", "Feather tepi (px)", 0, 50, "Blur halus tepi alpha"),
                ("edge", "Erode (-) / Dilate (+)", -5, 5, "Kecilkan/besarkan mask"),
                ("temporal", "Anti-flicker temporal", 0, 90, "Stabilkan alpha AI antar-frame"),
                ("downsample", "Downsample AI (0=auto)", 0, 100, "0 otomatis; 25 = 0.25 untuk 1080p")]:
            row, sld, val = self._slider_row(label, lo, hi, tip)
            sld.valueChanged.connect(self._on_settings_changed)
            lay.addLayout(row)
            self._sliders[key] = (sld, val)

        section("Masking Detail Kabel/Panel")
        self.chk_detail_rescue = QCheckBox(
            "Aktifkan masking detail dua jalur (mode Hybrid)")
        self.chk_detail_rescue.setToolTip(
            "Hybrid menjaga tubuh/kaus/rambut; Chroma detail menyelamatkan "
            "kabel/panel berwarna atau gelap yang terlewat AI")
        self.chk_detail_rescue.toggled.connect(self._on_settings_changed)
        lay.addWidget(self.chk_detail_rescue)
        detail_note = QLabel(
            "Hybrid menjaga tubuh, kaus putih, dan rambut. Jalur Chroma "
            "detail hanya menambah alpha pada kabel/panel berwarna atau "
            "gelap, jadi tidak membolongi foreground yang sudah aman.")
        detail_note.setObjectName("hint")
        detail_note.setWordWrap(True)
        lay.addWidget(detail_note)
        level_row = QHBoxLayout()
        level_row.addWidget(QLabel("Level Masking Detail:"))
        self.cmb_detail_level = QComboBox()
        self.cmb_detail_level.addItem("Seimbang (E)", "balanced")
        self.cmb_detail_level.addItem("Kuat (F)", "strong")
        self.cmb_detail_level.setToolTip(
            "Seimbang (E) bawaan preset Avatar Putih + Kabel. Kuat (F) "
            "membuka mask lebih awal bila kabel/panel masih kurang utuh; "
            "panel semi-transparan bisa menjadi lebih opaque")
        self.cmb_detail_level.currentIndexChanged.connect(
            self._on_detail_level_changed)
        level_row.addWidget(self.cmb_detail_level, stretch=1)
        lay.addLayout(level_row)
        self.btn_white_avatar_preset = QPushButton(
            "Preset Avatar Putih + Kabel")
        self.btn_white_avatar_preset.setToolTip(
            "Hybrid background putih + masking detail kabel/panel, "
            "export MOV ProRes 4444")
        self.btn_white_avatar_preset.clicked.connect(
            self._apply_white_avatar_preset)
        lay.addWidget(self.btn_white_avatar_preset)
        for key, label, lo, hi, tip in [
                ("detail_strength", "Kekuatan Masking Detail", 0, 100,
                 "Kekuatan alpha Chroma detail yang ditambahkan"),
                ("detail_similarity", "Similarity Detail", 0, 90,
                 "Tolerance jalur Chroma khusus kabel/panel"),
                ("detail_smoothness", "Smoothness Detail", 1, 90,
                 "Lebar transisi alpha jalur Chroma detail")]:
            row, sld, val = self._slider_row(label, lo, hi, tip)
            sld.valueChanged.connect(self._on_settings_changed)
            lay.addLayout(row)
            self._sliders[key] = (sld, val)

        section("Model AI (Robust Video Matting)")
        form = QFormLayout()
        self.cmb_provider = QComboBox()
        self.cmb_provider.addItem("Otomatis (CUDA bila ada)", "auto")
        self.cmb_provider.addItem("CUDA (NVIDIA)", "cuda")
        self.cmb_provider.addItem("CPU", "cpu")
        self.cmb_provider.currentIndexChanged.connect(self._on_settings_changed)
        form.addRow("Provider:", self.cmb_provider)
        lay.addLayout(form)
        self.lbl_model = QLabel("-")
        self.lbl_model.setObjectName("hint")
        self.lbl_model.setWordWrap(True)
        lay.addWidget(self.lbl_model)
        mrow = QHBoxLayout()
        self.btn_dl_fp16 = QPushButton("Unduh FP16 (CUDA)")
        self.btn_dl_fp32 = QPushButton("Unduh FP32 (CPU)")
        self.btn_dl_fp16.clicked.connect(lambda: self._download_model("fp16"))
        self.btn_dl_fp32.clicked.connect(lambda: self._download_model("fp32"))
        mrow.addWidget(self.btn_dl_fp16)
        mrow.addWidget(self.btn_dl_fp32)
        lay.addLayout(mrow)
        self.btn_pick_model = QPushButton("Pilih File .onnx Manual…")
        self.btn_pick_model.clicked.connect(self._pick_model)
        lay.addWidget(self.btn_pick_model)
        self.bar_download = QProgressBar()
        self.bar_download.setVisible(False)
        lay.addWidget(self.bar_download)

        section("Export Alpha Asli")
        self.cmb_format = QComboBox()
        for key, label in FORMAT_LABELS.items():
            self.cmb_format.addItem(label, key)
        self.cmb_format.currentIndexChanged.connect(self._on_settings_changed)
        lay.addWidget(self.cmb_format)
        eform = QFormLayout()
        self.spn_crf = QSpinBox()
        self.spn_crf.setRange(0, 63)
        self.spn_crf.setToolTip("WebM VP9: makin kecil makin bagus (file besar)")
        self.spn_crf.valueChanged.connect(self._on_settings_changed)
        eform.addRow("CRF WebM:", self.spn_crf)
        self.spn_bitrate = QSpinBox()
        self.spn_bitrate.setRange(0, 100000)
        self.spn_bitrate.setSuffix(" kbps")
        self.spn_bitrate.setToolTip("0 = mode CRF murni; >0 = target bitrate + CRF")
        self.spn_bitrate.valueChanged.connect(self._on_settings_changed)
        eform.addRow("Bitrate WebM:", self.spn_bitrate)
        lay.addLayout(eform)
        self.chk_audio = QCheckBox("Pertahankan audio asli (Opus/PCM/WAV)")
        self.chk_audio.toggled.connect(self._on_settings_changed)
        lay.addWidget(self.chk_audio)
        orow = QHBoxLayout()
        self.txt_output = QLineEdit()
        self.txt_output.setPlaceholderText("Folder output (kosong = sama dengan input)")
        self.txt_output.editingFinished.connect(self._on_settings_changed)
        btn_out = QPushButton("…")
        btn_out.clicked.connect(self._pick_output_dir)
        orow.addWidget(self.txt_output, stretch=1)
        orow.addWidget(btn_out)
        lay.addLayout(orow)
        onote = QLabel("Output tidak menimpa file lama: nama unik *_alpha, *_alpha_2, dst. "
                       "Resolusi ganjil WebM di-pad transparan 1px (tanpa distorsi).")
        onote.setObjectName("hint")
        onote.setWordWrap(True)
        lay.addWidget(onote)

        section("Preset")
        prow = QHBoxLayout()
        btn_reset = QPushButton("Reset Preset")
        btn_reset.clicked.connect(self._reset_preset)
        prow.addWidget(btn_reset)
        prow.addWidget(QLabel("Auto-save aktif"))
        lay.addLayout(prow)
        lay.addStretch()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(panel)
        scroll.setFixedWidth(368)
        return scroll

    # ------------------------------------------------------------- settings
    def _apply_settings_to_ui(self) -> None:
        s = self.settings
        self.cmb_mode.setCurrentIndex(max(self.cmb_mode.findData(s.mode), 0))
        self.cmb_format.setCurrentIndex(max(self.cmb_format.findData(s.export_format), 0))
        self.cmb_provider.setCurrentIndex(max(self.cmb_provider.findData(s.provider), 0))
        self.txt_hex.setText(s.key_color)
        self._update_color_button()
        vals = {"similarity": round(s.similarity * 100),
                "smoothness": round(s.smoothness * 100),
                "despill": round(s.despill * 100),
                "feather": round(s.feather_px * 10),
                "edge": s.edge_adjust,
                "temporal": round(s.temporal * 100),
                "downsample": round(s.downsample * 100),
                "detail_strength": round(s.detail_strength * 100),
                "detail_similarity": round(s.detail_similarity * 100),
                "detail_smoothness": round(s.detail_smoothness * 100)}
        for key, (sld, _val) in self._sliders.items():
            sld.setValue(vals[key])
        self.chk_detail_rescue.setChecked(s.detail_rescue)
        self.cmb_detail_level.setCurrentIndex(
            max(self.cmb_detail_level.findData(s.detail_level), 0))
        self.spn_crf.setValue(s.crf)
        self.spn_bitrate.setValue(s.bitrate_kbps)
        self.chk_audio.setChecked(s.keep_audio)
        self.chk_recursive.setChecked(s.recursive_folder)
        self.txt_output.setText(s.output_dir)
        self._update_slider_labels()

    def _collect_settings(self) -> ProcessingSettings:
        s = self.settings
        s.mode = self.cmb_mode.currentData()
        s.export_format = self.cmb_format.currentData()
        s.provider = self.cmb_provider.currentData()
        try:
            hex_to_rgb(self.txt_hex.text())
            s.key_color = self.txt_hex.text().strip()
        except ValueError:
            pass
        s.similarity = self._sliders["similarity"][0].value() / 100
        s.smoothness = self._sliders["smoothness"][0].value() / 100
        s.despill = self._sliders["despill"][0].value() / 100
        s.feather_px = self._sliders["feather"][0].value() / 10
        s.edge_adjust = self._sliders["edge"][0].value()
        s.temporal = self._sliders["temporal"][0].value() / 100
        s.downsample = self._sliders["downsample"][0].value() / 100
        s.detail_rescue = self.chk_detail_rescue.isChecked()
        s.detail_level = self.cmb_detail_level.currentData()
        s.detail_strength = self._sliders["detail_strength"][0].value() / 100
        s.detail_similarity = (
            self._sliders["detail_similarity"][0].value() / 100)
        s.detail_smoothness = (
            self._sliders["detail_smoothness"][0].value() / 100)
        s.crf = self.spn_crf.value()
        s.bitrate_kbps = self.spn_bitrate.value()
        s.keep_audio = self.chk_audio.isChecked()
        s.recursive_folder = self.chk_recursive.isChecked()
        s.output_dir = self.txt_output.text().strip()
        return s.validate()

    def _update_slider_labels(self) -> None:
        fmt = {"similarity": "{:.2f}", "smoothness": "{:.2f}", "despill": "{:.2f}",
               "temporal": "{:.2f}", "downsample": "{:.2f}",
               "detail_strength": "{:.2f}", "detail_similarity": "{:.2f}",
               "detail_smoothness": "{:.2f}"}
        s = self._collect_settings()
        values = {"similarity": s.similarity, "smoothness": s.smoothness,
                  "despill": s.despill, "feather": s.feather_px,
                  "edge": s.edge_adjust, "temporal": s.temporal,
                  "downsample": s.downsample,
                  "detail_strength": s.detail_strength,
                  "detail_similarity": s.detail_similarity,
                  "detail_smoothness": s.detail_smoothness}
        for key, (_sld, val) in self._sliders.items():
            if key == "downsample" and values[key] == 0:
                val.setText("auto")
            elif key in fmt:
                val.setText(fmt[key].format(values[key]))
            elif key == "feather":
                val.setText(f"{values[key]:.1f}")
            else:
                val.setText(str(values[key]))

    def _on_detail_level_changed(self, *_args) -> None:
        if self._building:
            return
        # Level menentukan threshold mask; strength bawaan mengikuti
        # prototype E=0,92 dan F=1,00, lalu tetap bisa digeser manual.
        level = self.cmb_detail_level.currentData()
        self._sliders["detail_strength"][0].setValue(
            100 if level == "strong" else 92)
        self._on_settings_changed()

    def _on_settings_changed(self, *_args) -> None:
        if self._building:
            return
        self._update_slider_labels()
        self._refresh_estimates()
        if self.settings.mode == "chroma":
            self._refresh_preview()
        self._save_timer.start()

    def _autosave(self) -> None:
        try:
            save_preset(self._collect_settings())
        except Exception as exc:
            self.log(f"PERINGATAN: auto-save preset gagal: {exc}")

    def _apply_white_avatar_preset(self) -> None:
        # Kumpulkan UI dulu agar model/provider/output pengguna dipertahankan.
        self.settings = apply_white_avatar_cable_preset(
            self._collect_settings())
        self._building = True
        self._apply_settings_to_ui()
        self._building = False
        self._update_color_button()
        self._refresh_estimates()
        self._autosave()
        if self.settings.mode == "chroma" or self._preview_runner is not None:
            self._refresh_preview()
        self.log("Preset Avatar Putih + Kabel diterapkan: Hybrid #ffffff, "
                 "masking detail aktif, export MOV ProRes 4444.")

    def _reset_preset(self) -> None:
        self.settings = ProcessingSettings()
        self._building = True
        self._apply_settings_to_ui()
        self._building = False
        self._autosave()
        self._refresh_preview()
        self.log("Preset direset ke bawaan.")

    # ---------------------------------------------------------------- queue
    def log(self, message: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        self.txt_log.appendPlainText(f"[{stamp}] {message}")

    def add_paths(self, paths: list[str]) -> None:
        files = collect_videos(paths, recursive=self.chk_recursive.isChecked())
        if not files:
            self.log("Tidak ada video (.mp4/.mov/.webm/.mkv) ditemukan dari pilihan itu.")
            return
        existing = {str(q["path"]) for q in self.queue}
        added = 0
        for f in files:
            if str(f) in existing:
                continue
            try:
                info = probe_video(f)
            except Exception as exc:
                self.log(f"ERROR metadata {f.name}: {exc}")
                continue
            self.queue.append({"path": f, "info": info, "status": "Menunggu"})
            added += 1
        self._refresh_table()
        self.log(f"{added} video ditambahkan ke antrean (total {len(self.queue)}).")
        if added and self.table.currentRow() < 0:
            self.table.selectRow(0)

    def _refresh_table(self) -> None:
        self.table.setRowCount(len(self.queue))
        for i, q in enumerate(self.queue):
            info: VideoInfo = q["info"]
            est = estimate_seconds(info, self.settings.mode, self.settings.provider)
            cells = [q["path"].name, f"{info.width}x{info.height}",
                     f"{info.fps:.2f}", f"{info.duration_s:.1f} dtk",
                     format_duration(est), q["status"]]
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if c == 0:
                    item.setToolTip(str(q["path"]))
                self.table.setItem(i, c, item)

    def _refresh_estimates(self) -> None:
        if self.queue:
            self._refresh_table()

    def _add_files_dialog(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self, "Pilih Video", "",
            "Video (*.mp4 *.mov *.webm *.mkv);;Semua File (*)")
        if files:
            self.add_paths(files)

    def _add_folder_dialog(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Pilih Folder Video")
        if folder:
            self.add_paths([folder])

    def _remove_selected(self) -> None:
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True)
        for r in rows:
            if 0 <= r < len(self.queue):
                del self.queue[r]
        self._refresh_table()

    def _clear_queue(self) -> None:
        self.queue.clear()
        self._refresh_table()
        self.preview.set_images(None, None)
        self._preview_frame = None

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.toLocalFile()]
        if paths:
            self.add_paths(paths)

    # -------------------------------------------------------------- preview
    def _selected(self) -> dict | None:
        row = self.table.currentRow()
        return self.queue[row] if 0 <= row < len(self.queue) else None

    def _on_queue_selected(self) -> None:
        q = self._selected()
        if not q:
            return
        total = max(q["info"].frame_count, 1)
        self.sld_frame.setRange(0, total - 1)
        self.sld_frame.setValue(min(total // 2, total - 1))
        self._load_preview_frame()

    def _load_preview_frame(self) -> None:
        q = self._selected()
        if not q:
            return
        idx = self.sld_frame.value()
        self.lbl_frame.setText(f"{idx} / {max(q['info'].frame_count - 1, 0)}")
        cap = cv2.VideoCapture(str(q["path"]))
        try:
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, frame = cap.read()
        finally:
            cap.release()
        if not ok or frame is None:
            self.log(f"PERINGATAN: frame {idx} tidak bisa dibaca dari {q['path'].name}")
            return
        self._preview_frame = frame
        self._refresh_preview()

    def _preview_alpha(self, force_ai: bool) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
        """(fg_bgr_despill, alpha, spill_map) untuk frame preview."""
        frame = self._preview_frame
        if frame is None:
            return None
        s = self._collect_settings()
        ai_alpha = None
        if s.mode != "chroma":
            if not force_ai and self._preview_runner is None:
                return None  # tunggu tombol Proses Preview AI
            if self._preview_runner is None:
                model = find_existing_model(s.model_path)
                if model is None:
                    raise FileNotFoundError("Model RVM belum ada; unduh/pilih .onnx dulu.")
                self._preview_runner = RVMRunner(model, s.provider, log=self.log)
            self._preview_runner.reset()
            ai_alpha = self._preview_runner.process(frame, s.downsample)
        # Logika matte persis pipeline, termasuk masking detail dua jalur.
        return matte_frame_with_ai_alpha(frame, s, ai_alpha)

    def _refresh_preview(self, force_ai: bool = False) -> None:
        frame = self._preview_frame
        if frame is None:
            return
        original = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        try:
            result = self._preview_alpha(force_ai)
        except Exception as exc:
            self.log(f"ERROR preview: {exc}")
            self.preview.set_images(original, original)
            return
        if result is None:
            self.preview.set_images(original, original)
            self.lbl_frame.setText(self.lbl_frame.text() + " (klik Proses Preview AI)")
            return
        fg, alpha, spill = result
        rgba = chroma.compose_rgba(fg, alpha)
        mode = self.cmb_preview.currentText()
        if mode.startswith("Original"):
            shown = original
        elif mode.startswith("Alpha"):
            gray = (alpha * 255).astype(np.uint8)
            shown = np.repeat(gray[..., None], 3, axis=2)
        elif mode.startswith("Despill"):
            base = chroma.over_checkerboard(rgba).astype(np.float32)
            tint = np.zeros_like(base)
            tint[..., 0] = 255
            w = np.clip(spill * 2.5, 0, 1)[..., None]
            shown = np.clip(base * (1 - w) + tint * w, 0, 255).astype(np.uint8)
        else:
            shown = chroma.over_checkerboard(rgba)
        self.preview.set_images(original, shown)

    def _on_split_changed(self, *_args) -> None:
        self.preview.split_enabled = self.chk_split.isChecked()
        self.preview.split = self.sld_split.value() / 100
        self.preview.update()

    # ---------------------------------------------------------------- color
    def _update_color_button(self) -> None:
        color = self.txt_hex.text().strip() or "#00b140"
        self.btn_color.setStyleSheet(
            f"background: {color}; color: #111; font-weight: 700; border-radius: 8px; padding: 7px 12px;")

    def _set_key_color(self, hex_value: str) -> None:
        self.txt_hex.setText(hex_value)
        self._update_color_button()
        self._on_settings_changed()

    def _on_hex_edited(self) -> None:
        try:
            rgb = hex_to_rgb(self.txt_hex.text())
        except ValueError as exc:
            QMessageBox.warning(self, "Warna tidak valid", str(exc))
            self.txt_hex.setText(self.settings.key_color)
            return
        self._set_key_color(rgb_to_hex(rgb))

    def _pick_color_dialog(self) -> None:
        current = QColor(self.txt_hex.text())
        chosen = QColorDialog.getColor(current, self, "Pilih Warna Background")
        if chosen.isValid():
            self._set_key_color(chosen.name())

    def _on_eyedropper(self, active: bool) -> None:
        self.preview.eyedropper = active
        self.preview.setCursor(Qt.CursorShape.CrossCursor if active
                               else Qt.CursorShape.ArrowCursor)
        self.preview.update()

    def _on_color_picked(self, r: int, g: int, b: int) -> None:
        self._set_key_color(rgb_to_hex((r, g, b)))
        self.btn_eyedropper.setChecked(False)
        self.log(f"Warna key dari eyedropper: {rgb_to_hex((r, g, b))}")

    # ---------------------------------------------------------------- model
    def _refresh_model_status(self) -> None:
        model = find_existing_model(self.settings.model_path)
        providers = ""
        try:
            import onnxruntime as ort
            providers = ", ".join(ort.get_available_providers())
        except Exception as exc:
            providers = f"onnxruntime tidak tersedia ({exc})"
        if model:
            self.lbl_model.setText(f"Model: {model.name} ({model.stat().st_size/1e6:.1f} MB)\n"
                                   f"Provider: {providers}")
        else:
            self.lbl_model.setText("Model belum ada. Unduh FP16 untuk CUDA/RTX atau "
                                   f"FP32 untuk CPU.\nProvider: {providers}")

    def _download_model(self, kind: str) -> None:
        if self.downloader and self.downloader.isRunning():
            return
        self.bar_download.setVisible(True)
        self.bar_download.setRange(0, 0)
        self.downloader = DownloadWorker(kind, self)
        self.downloader.log.connect(self.log)
        self.downloader.progress.connect(self._on_download_progress)
        self.downloader.done.connect(self._on_download_done)
        self.downloader.failed.connect(self._on_download_failed)
        self.downloader.start()

    def _on_download_progress(self, done: int, total: int) -> None:
        if total > 0:
            self.bar_download.setRange(0, total)
            self.bar_download.setValue(done)
            self.bar_download.setFormat(f"Unduh model: {done/1e6:.1f}/{total/1e6:.1f} MB")

    def _on_download_done(self, path: str) -> None:
        self.bar_download.setVisible(False)
        self.settings.model_path = path
        self._preview_runner = None
        self._autosave()
        self._refresh_model_status()
        self.log(f"Model siap dipakai: {path}")

    def _on_download_failed(self, error: str) -> None:
        self.bar_download.setVisible(False)
        self.log(f"ERROR unduh model: {error}")
        QMessageBox.warning(self, "Unduh Model Gagal", error)

    def _pick_model(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Pilih Model RVM .onnx", "", "ONNX (*.onnx)")
        if path:
            self.settings.model_path = path
            self._preview_runner = None
            self._autosave()
            self._refresh_model_status()
            self.log(f"Model manual dipilih: {path}")

    def _pick_output_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Pilih Folder Output")
        if folder:
            self.txt_output.setText(folder)
            self._on_settings_changed()

    # ---------------------------------------------------------------- batch
    def _start_batch(self) -> None:
        if not self.queue:
            QMessageBox.information(self, "Antrean kosong",
                                    "Tambahkan video terlebih dahulu.")
            return
        if self.worker and self.worker.isRunning():
            return
        settings = self._collect_settings()
        self._autosave()
        for q in self.queue:
            q["status"] = "Menunggu"
        self._refresh_table()
        self.worker = BatchWorker([q["path"] for q in self.queue], settings, self)
        self.worker.log.connect(self.log)
        self.worker.file_progress.connect(self._on_file_progress)
        self.worker.file_done.connect(self._on_file_done)
        self.worker.file_failed.connect(self._on_file_failed)
        self.worker.finished_all.connect(self._on_batch_finished)
        self.btn_start.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.bar_all.setValue(0)
        self.worker.start()

    def _cancel_batch(self) -> None:
        if self.worker:
            self.worker.cancel()
            self.log("Permintaan batal dikirim; berhenti aman di frame berikutnya…")
            self.btn_cancel.setEnabled(False)

    def _on_file_progress(self, index: int, frame: int, total: int, eta: float) -> None:
        if total > 0:
            self.bar_file.setValue(int(frame / total * 100))
            overall = (index + frame / total) / max(len(self.queue), 1)
            self.bar_all.setValue(int(overall * 100))
        self.lbl_eta.setText(f"ETA file ini: {format_duration(eta)}")
        if 0 <= index < len(self.queue):
            self.queue[index]["status"] = f"Proses {frame}/{total}"
            item = self.table.item(index, 5)
            if item:
                item.setText(self.queue[index]["status"])

    def _on_file_done(self, index: int, output: str) -> None:
        if 0 <= index < len(self.queue):
            self.queue[index]["status"] = "Selesai"
            self._refresh_table()
        self.log(f"Output jadi: {output}")

    def _on_file_failed(self, index: int, error: str) -> None:
        if 0 <= index < len(self.queue):
            self.queue[index]["status"] = "Gagal/Batal"
            self._refresh_table()

    def _on_batch_finished(self, ok: int, fail: int) -> None:
        self.btn_start.setEnabled(True)
        self.btn_cancel.setEnabled(False)
        self.lbl_eta.setText("")
        self.bar_file.setValue(100 if ok else 0)
        self.log(f"Batch selesai: {ok} sukses, {fail} gagal/batal.")

    def _save_log(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Simpan Log", "alpharoto-log.txt",
                                              "Teks (*.txt)")
        if path:
            Path(path).write_text(self.txt_log.toPlainText(), encoding="utf-8")

    def closeEvent(self, event) -> None:
        if self.worker and self.worker.isRunning():
            answer = QMessageBox.question(
                self, "Proses Berjalan",
                "Batch masih berjalan. Batalkan dan keluar?")
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self.worker.cancel()
            self.worker.wait(5000)
        self._autosave()
        super().closeEvent(event)


def run() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setStyleSheet(STYLESHEET)
    window = MainWindow()
    window.show()
    return app.exec()
