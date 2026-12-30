"""Alpha MOV Player — pemutar khusus untuk menguji alpha channel video.

Berbeda dari pemutar bawaan Windows yang sering menampilkan alpha ProRes /
WebM sebagai hitam, player ini men-decode frame RGBA lewat FFmpeg lalu
meng-composite-nya di atas preset background/checker pilihan pengguna.
Verdict background dihitung dari statistik alpha frame nyata.
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PySide6.QtCore import QThread, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QColor, QDragEnterEvent, QDropEvent, QImage,
                           QKeyEvent, QMouseEvent, QPainter, QPen, QPixmap,
                           QWheelEvent)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox,
                               QColorDialog, QComboBox, QFileDialog,
                               QGridLayout, QHBoxLayout, QLabel, QMainWindow,
                               QMessageBox, QProgressBar, QPushButton,
                               QScrollArea, QSlider, QVBoxLayout, QWidget)

from .. import __version__
from ..core.alpha_player import (BACKGROUND_PRESETS, IMAGE_EXTENSIONS,
                                 PLAYER_EXTENSIONS, AlphaVideoInfo,
                                 alpha_mask_rgb, analyze_alpha,
                                 build_decode_command, composite_over_background,
                                 make_background, probe_alpha_video)
from ..core.ffmpeg_tools import find_ffmpeg
from ..core.settings import hex_to_rgb, rgb_to_hex
from .preview import rgb_to_qimage
from .theme import STYLESHEET

VIEW_MODES = (
    ("composite", "Composite di atas Background"),
    ("mask", "Alpha Mask (putih = opaque)"),
    ("rgb", "RGB Mentah (abaikan alpha)"),
    ("split", "Split: Composite | Alpha Mask"),
)

LEVEL_COLORS = {"good": "#35c759", "warn": "#ffb340", "bad": "#ff5a5a",
                "unknown": "#9aa3ad"}


def _fmt_time(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    m, s = divmod(seconds, 60)
    return f"{int(m):02d}:{s:05.2f}"


class FrameCanvas(QWidget):
    """Kanvas frame dengan zoom roda mouse, pan drag, klik ganda = fit."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(520, 340)
        self.setMouseTracking(True)
        self._left: np.ndarray | None = None
        self._right: np.ndarray | None = None
        self.split = 0.5
        self._fit = True
        self._scale = 1.0
        self._offset_x = 0.0
        self._offset_y = 0.0
        self._drag_start = None
        self._drag_offset = (0.0, 0.0)
        self.placeholder = ("Seret file .MOV / .WebM alpha ke sini\n"
                            "atau klik Buka Video Alpha…")

    def set_images(self, left: np.ndarray | None,
                   right: np.ndarray | None = None, split: float = 0.5) -> None:
        old_shape = None if self._left is None else self._left.shape
        self._left = left
        self._right = right
        self.split = split
        if left is not None and (old_shape is None or old_shape[:2] != left.shape[:2]):
            self.reset_view()
        self.update()

    def reset_view(self) -> None:
        self._fit = True
        self._scale = 1.0
        self.update()

    def zoom_100(self) -> None:
        if self._left is None:
            return
        h, w = self._left.shape[:2]
        self._fit = False
        self._scale = 1.0
        self._offset_x = (self.width() - w) / 2
        self._offset_y = (self.height() - h) / 2
        self.update()

    def _rect(self) -> tuple[float, float, float, float]:
        img = self._left
        if img is None:
            return 0, 0, self.width(), self.height()
        ih, iw = img.shape[:2]
        if self._fit:
            s = min(self.width() / iw, self.height() / ih)
            w, h = iw * s, ih * s
            return (self.width() - w) / 2, (self.height() - h) / 2, w, h
        return self._offset_x, self._offset_y, iw * self._scale, ih * self._scale

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self._left is None:
            return
        x, y, w, _h = self._rect()
        iw = self._left.shape[1]
        cur = w / iw
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        new = min(max(cur * factor, 0.03), 40.0)
        pos = event.position()
        self._offset_x = pos.x() - (pos.x() - x) * new / cur
        self._offset_y = pos.y() - (pos.y() - y) * new / cur
        self._scale = new
        self._fit = False
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start = event.position()
            x, y, _w, _h = self._rect()
            self._drag_offset = (x, y)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_start is not None and self._left is not None:
            delta = event.position() - self._drag_start
            _x, _y, w, _h = self._rect()
            self._scale = w / self._left.shape[1]
            self._offset_x = self._drag_offset[0] + delta.x()
            self._offset_y = self._drag_offset[1] + delta.y()
            self._fit = False
            self.update()

    def mouseReleaseEvent(self, _event: QMouseEvent) -> None:
        self._drag_start = None

    def mouseDoubleClickEvent(self, _event: QMouseEvent) -> None:
        self.reset_view()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#0d0f12"))
        if self._left is None:
            painter.setPen(QColor("#9aa3ad"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                             self.placeholder)
            return
        x, y, w, h = self._rect()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform,
                              w < self._left.shape[1])
        pix = QPixmap.fromImage(rgb_to_qimage(self._left))
        painter.drawPixmap(int(x), int(y), int(w), int(h), pix)
        if self._right is not None:
            split_x = x + w * self.split
            painter.save()
            painter.setClipRect(int(split_x), int(y), int(x + w - split_x), int(h))
            right = QPixmap.fromImage(rgb_to_qimage(self._right))
            painter.drawPixmap(int(x), int(y), int(w), int(h), right)
            painter.restore()
            painter.setPen(QPen(QColor("#2f7cf6"), 2))
            painter.drawLine(int(split_x), int(y), int(split_x), int(y + h))
            painter.setPen(QColor("#ffffff"))
            painter.drawText(int(x) + 8, int(y) + 18, "Composite")
            painter.drawText(int(x + w) - 82, int(y) + 18, "Alpha Mask")
        painter.setPen(QPen(QColor("#3a414b"), 1))
        painter.drawRect(int(x), int(y), int(w) - 1, int(h) - 1)


class DecodeWorker(QThread):
    """Decode RGBA dari FFmpeg dengan pacing sesuai FPS/speed."""

    frame_ready = Signal(int, int, object)       # generation, frame index, RGBA
    playback_finished = Signal(int, str)         # generation, error ("" = EOF)

    def __init__(self, ffmpeg_exe: str, info: AlphaVideoInfo, start_frame: int,
                 speed: float, generation: int, single_frame: bool = False,
                 parent=None):
        super().__init__(parent)
        self.ffmpeg_exe = ffmpeg_exe
        self.info = info
        self.start_frame = max(0, int(start_frame))
        self.speed = max(0.05, float(speed))
        self.generation = generation
        self.single_frame = single_frame
        self._stop = False
        self._proc: subprocess.Popen | None = None

    def request_stop(self) -> None:
        self._stop = True
        proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass

    def _read_exact(self, stream, size: int) -> bytes:
        chunks = []
        remaining = size
        while remaining > 0 and not self._stop:
            chunk = stream.read(remaining)
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)

    def run(self) -> None:  # noqa: C901 - alur decode memang linear
        error = ""
        frame_bytes = self.info.width * self.info.height * 4
        start_s = self.start_frame / self.info.fps if self.info.fps > 0 else 0.0
        cmd = build_decode_command(self.ffmpeg_exe, self.info, start_s)
        try:
            self._proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            assert self._proc.stdout is not None
            index = self.start_frame
            epoch = time.monotonic()
            epoch_index = index
            while not self._stop:
                raw = self._read_exact(self._proc.stdout, frame_bytes)
                if len(raw) < frame_bytes:
                    break
                frame = np.frombuffer(raw, dtype=np.uint8).reshape(
                    self.info.height, self.info.width, 4).copy()
                self.frame_ready.emit(self.generation, index, frame)
                index += 1
                if self.single_frame:
                    break
                # Pacing: tidur sampai frame berikutnya jatuh tempo. Bila
                # decode tertinggal jauh, reset epoch agar tidak burst.
                due = epoch + (index - epoch_index) / (self.info.fps * self.speed)
                delay = due - time.monotonic()
                if delay < -0.5:
                    epoch = time.monotonic()
                    epoch_index = index
                elif delay > 0:
                    deadline = time.monotonic() + delay
                    while not self._stop and time.monotonic() < deadline:
                        time.sleep(min(0.01, max(0.0, deadline - time.monotonic())))
            if not self._stop and not self.single_frame:
                # EOF normal bila proses selesai; laporkan error FFmpeg bila ada.
                try:
                    _out, err = self._proc.communicate(timeout=2)
                    if self._proc.returncode not in (0, None) and err:
                        error = err.decode("utf-8", "replace").strip()[-500:]
                except Exception:
                    pass
        except Exception as exc:  # tampilkan apa adanya ke UI
            if not self._stop:
                error = str(exc)
        finally:
            proc = self._proc
            if proc is not None and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=2)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
            self._proc = None
        if not self._stop:
            self.playback_finished.emit(self.generation, error)


class AlphaPlayerWindow(QMainWindow):
    def __init__(self, initial_path: str | Path | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Alpha MOV Player {__version__}")
        self.resize(1240, 800)
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self.ffmpeg = find_ffmpeg()
        self.info: AlphaVideoInfo | None = None
        self.current_frame: np.ndarray | None = None
        self.current_index = 0
        self.playing = False
        self._generation = 0
        self._worker: DecodeWorker | None = None
        self._preset_id = "checker_light"
        self._custom_color = (32, 180, 190)
        self._custom_image: np.ndarray | None = None
        self._custom_image_name = ""
        self._bg_cache: tuple | None = None
        self._bg_cached: np.ndarray | None = None
        self._stats_counter = 0
        self._audio_player = None
        self._audio_output = None
        self._init_audio()

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)
        root.addLayout(self._build_header())
        body = QHBoxLayout()
        body.setSpacing(14)
        body.addWidget(self._build_canvas_area(), stretch=1)
        body.addWidget(self._build_side_panel())
        root.addLayout(body, stretch=1)
        root.addLayout(self._build_transport())
        self.setCentralWidget(central)
        self._set_controls_enabled(False)
        if not self.ffmpeg:
            self.lbl_status.setText(
                "FFmpeg tidak ditemukan — pasang imageio-ffmpeg atau letakkan "
                "ffmpeg.exe di samping aplikasi.")
        if initial_path:
            QTimer.singleShot(0, lambda: self.open_path(initial_path))

    # ---------------------------------------------------------------- audio
    def _init_audio(self) -> None:
        """Audio opsional via QtMultimedia; visual alpha tidak bergantung padanya."""
        try:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

            self._audio_output = QAudioOutput(self)
            self._audio_output.setVolume(0.8)
            self._audio_player = QMediaPlayer(self)
            self._audio_player.setAudioOutput(self._audio_output)
            self._audio_player.errorOccurred.connect(
                lambda _e, msg: self.lbl_status.setText(
                    f"Audio tidak bisa diputar ({msg}); video alpha tetap jalan."))
        except Exception:
            self._audio_player = None
            self._audio_output = None

    # ------------------------------------------------------------------- UI
    def _build_header(self) -> QHBoxLayout:
        row = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("Alpha MOV Player")
        title.setObjectName("title")
        sub = QLabel("Tes background hilang: composite frame RGBA asli di atas "
                     "checker / preset background")
        sub.setObjectName("subtitle")
        title_box.addWidget(title)
        title_box.addWidget(sub)
        row.addLayout(title_box)
        row.addStretch()
        self.btn_open = QPushButton("Buka Video Alpha…")
        self.btn_open.setObjectName("primary")
        self.btn_open.clicked.connect(self._open_dialog)
        row.addWidget(self.btn_open)
        self.btn_snapshot = QPushButton("Snapshot PNG…")
        self.btn_snapshot.clicked.connect(self._save_snapshot)
        row.addWidget(self.btn_snapshot)
        self.btn_full = QPushButton("Fullscreen (F)")
        self.btn_full.clicked.connect(self._toggle_fullscreen)
        row.addWidget(self.btn_full)
        return row

    def _build_canvas_area(self) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.canvas = FrameCanvas()
        lay.addWidget(self.canvas, stretch=1)
        row = QHBoxLayout()
        self.lbl_file = QLabel("Belum ada video dibuka.")
        self.lbl_file.setObjectName("hint")
        self.lbl_file.setWordWrap(True)
        row.addWidget(self.lbl_file, stretch=1)
        btn_fit = QPushButton("Fit")
        btn_fit.clicked.connect(self.canvas.reset_view)
        btn_100 = QPushButton("100%")
        btn_100.clicked.connect(self.canvas.zoom_100)
        row.addWidget(btn_fit)
        row.addWidget(btn_100)
        lay.addLayout(row)
        self.lbl_status = QLabel(
            "Tips: checker terlihat di area transparan. Ganti ke hijau/magenta "
            "untuk memburu halo tepi; Alpha Mask putih = opaque, hitam = hilang.")
        self.lbl_status.setObjectName("hint")
        self.lbl_status.setWordWrap(True)
        lay.addWidget(self.lbl_status)
        return box

    def _build_side_panel(self) -> QWidget:
        panel = QWidget()
        panel.setObjectName("panel")
        panel.setFixedWidth(330)
        outer = QVBoxLayout(panel)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)

        def section(text):
            lbl = QLabel(text)
            lbl.setObjectName("section")
            lay.addWidget(lbl)
            return lbl

        section("Verdict Background")
        self.lbl_verdict = QLabel("Buka video untuk mulai menguji.")
        self.lbl_verdict.setWordWrap(True)
        self.lbl_verdict.setStyleSheet(
            "font-size:15px; font-weight:700; color:#9aa3ad;")
        lay.addWidget(self.lbl_verdict)
        self.lbl_verdict_detail = QLabel(
            "Verdict dihitung dari alpha frame nyata, bukan ekstensi file.")
        self.lbl_verdict_detail.setObjectName("hint")
        self.lbl_verdict_detail.setWordWrap(True)
        lay.addWidget(self.lbl_verdict_detail)
        self.lbl_info = QLabel("-")
        self.lbl_info.setObjectName("hint")
        self.lbl_info.setWordWrap(True)
        lay.addWidget(self.lbl_info)

        self._stat_bars: dict[str, QProgressBar] = {}
        for key, label in (("transparent", "Transparan"),
                           ("semi", "Semi-transparan / tepi"),
                           ("opaque", "Opaque")):
            lay.addWidget(QLabel(label))
            bar = QProgressBar()
            bar.setRange(0, 1000)
            bar.setFormat("%v‰")
            lay.addWidget(bar)
            self._stat_bars[key] = bar
        self.lbl_alpha_detail = QLabel("Alpha frame: -")
        self.lbl_alpha_detail.setObjectName("hint")
        self.lbl_alpha_detail.setWordWrap(True)
        lay.addWidget(self.lbl_alpha_detail)

        section("Preset Background")
        grid = QGridLayout()
        grid.setSpacing(6)
        self._preset_group = QButtonGroup(self)
        self._preset_group.setExclusive(True)
        self._preset_buttons: dict[str, QPushButton] = {}
        for i, preset in enumerate(BACKGROUND_PRESETS):
            btn = QPushButton(preset["label"])
            btn.setCheckable(True)
            btn.setToolTip(f"Background: {preset['label']}")
            if preset["kind"] == "solid":
                r, g, b = preset["colors"][0]
                fg = "#111111" if (r + g + b) > 430 else "#ffffff"
                btn.setStyleSheet(
                    f"QPushButton {{ background: rgb({r},{g},{b}); color:{fg}; }}"
                    "QPushButton:checked { border:2px solid #2f7cf6; }")
            btn.clicked.connect(
                lambda _checked=False, pid=preset["id"]: self._select_preset(pid))
            self._preset_group.addButton(btn)
            self._preset_buttons[preset["id"]] = btn
            grid.addWidget(btn, i // 2, i % 2)
        lay.addLayout(grid)
        self._preset_buttons[self._preset_id].setChecked(True)

        row = QHBoxLayout()
        row.addWidget(QLabel("Ukuran checker"))
        self.sld_checker = QSlider(Qt.Orientation.Horizontal)
        self.sld_checker.setRange(6, 96)
        self.sld_checker.setValue(24)
        self.sld_checker.valueChanged.connect(lambda _v: self._render_current())
        row.addWidget(self.sld_checker, stretch=1)
        self.lbl_checker = QLabel("24 px")
        self.sld_checker.valueChanged.connect(
            lambda v: self.lbl_checker.setText(f"{v} px"))
        row.addWidget(self.lbl_checker)
        lay.addLayout(row)

        crow = QHBoxLayout()
        self.btn_custom_color = QPushButton("Pilih Warna Custom…")
        self.btn_custom_color.clicked.connect(self._pick_custom_color)
        crow.addWidget(self.btn_custom_color)
        self.btn_custom_image = QPushButton("Gambar Background…")
        self.btn_custom_image.clicked.connect(self._pick_custom_image)
        crow.addWidget(self.btn_custom_image)
        lay.addLayout(crow)
        self.lbl_custom = QLabel("Custom: warna #20b4be • gambar belum dipilih")
        self.lbl_custom.setObjectName("hint")
        self.lbl_custom.setWordWrap(True)
        lay.addWidget(self.lbl_custom)

        section("Mode Tampilan")
        self.cmb_view = QComboBox()
        for key, label in VIEW_MODES:
            self.cmb_view.addItem(label, key)
        self.cmb_view.currentIndexChanged.connect(lambda _i: self._render_current())
        lay.addWidget(self.cmb_view)
        srow = QHBoxLayout()
        srow.addWidget(QLabel("Posisi split"))
        self.sld_split = QSlider(Qt.Orientation.Horizontal)
        self.sld_split.setRange(5, 95)
        self.sld_split.setValue(50)
        self.sld_split.valueChanged.connect(lambda _v: self._render_current())
        srow.addWidget(self.sld_split, stretch=1)
        lay.addLayout(srow)
        note = QLabel(
            "Cara membaca: bila checker/preset terlihat menembus area yang "
            "seharusnya background, alpha bekerja. Bila preset tidak pernah "
            "terlihat dan mask putih penuh, background belum hilang.")
        note.setObjectName("hint")
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addStretch()
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        return panel

    def _build_transport(self) -> QHBoxLayout:
        row = QHBoxLayout()
        self.btn_prev = QPushButton("⏮ Frame")
        self.btn_prev.setToolTip("Frame sebelumnya (←)")
        self.btn_prev.clicked.connect(lambda: self._step(-1))
        self.btn_play = QPushButton("▶ Play")
        self.btn_play.setObjectName("primary")
        self.btn_play.setToolTip("Play / pause (Space)")
        self.btn_play.clicked.connect(self._toggle_play)
        self.btn_next = QPushButton("Frame ⏭")
        self.btn_next.setToolTip("Frame berikutnya (→)")
        self.btn_next.clicked.connect(lambda: self._step(1))
        row.addWidget(self.btn_prev)
        row.addWidget(self.btn_play)
        row.addWidget(self.btn_next)
        self.sld_seek = QSlider(Qt.Orientation.Horizontal)
        self.sld_seek.setRange(0, 0)
        self.sld_seek.sliderReleased.connect(
            lambda: self._seek(self.sld_seek.value(), keep_playing=self.playing))
        self.sld_seek.valueChanged.connect(self._on_seek_preview)
        row.addWidget(self.sld_seek, stretch=1)
        self.lbl_time = QLabel("00:00.00 / 00:00.00 • frame -")
        row.addWidget(self.lbl_time)
        self.chk_loop = QCheckBox("Loop")
        self.chk_loop.setChecked(True)
        row.addWidget(self.chk_loop)
        self.cmb_speed = QComboBox()
        for speed in (0.25, 0.5, 1.0, 1.5, 2.0):
            self.cmb_speed.addItem(f"{speed:g}x", speed)
        self.cmb_speed.setCurrentIndex(2)
        self.cmb_speed.currentIndexChanged.connect(self._on_speed_changed)
        row.addWidget(self.cmb_speed)
        row.addWidget(QLabel("Volume"))
        self.sld_volume = QSlider(Qt.Orientation.Horizontal)
        self.sld_volume.setRange(0, 100)
        self.sld_volume.setValue(80)
        self.sld_volume.setFixedWidth(80)
        self.sld_volume.valueChanged.connect(self._on_volume_changed)
        row.addWidget(self.sld_volume)
        return row

    def _set_controls_enabled(self, enabled: bool) -> None:
        for widget in (self.btn_prev, self.btn_play, self.btn_next,
                       self.sld_seek, self.btn_snapshot):
            widget.setEnabled(enabled)
        self.sld_volume.setEnabled(
            enabled and self._audio_player is not None
            and bool(self.info and self.info.has_audio))

    # -------------------------------------------------------------- membuka
    def _open_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Buka video alpha", "",
            "Video alpha (*.mov *.webm *.mkv *.mp4 *.m4v *.avi);;Semua file (*)")
        if path:
            self.open_path(path)

    def open_path(self, path: str | Path) -> bool:
        p = Path(path)
        if p.suffix.lower() in IMAGE_EXTENSIONS:
            return self._load_custom_image(p)
        if p.suffix.lower() not in PLAYER_EXTENSIONS:
            QMessageBox.warning(self, "Format tidak didukung",
                                f"File ini bukan video player: {p.name}")
            return False
        if not self.ffmpeg:
            QMessageBox.critical(self, "FFmpeg tidak ditemukan",
                                 "Alpha MOV Player membutuhkan FFmpeg "
                                 "(imageio-ffmpeg) untuk membaca alpha.")
            return False
        self._stop_worker()
        self._set_playing(False)
        try:
            info = probe_alpha_video(self.ffmpeg, p)
        except Exception as exc:
            QMessageBox.critical(self, "Gagal membuka video", str(exc))
            self.lbl_status.setText(f"Gagal membuka {p.name}: {exc}")
            return False
        self.info = info
        self.current_frame = None
        self.current_index = 0
        self._bg_cache = None
        self.setWindowTitle(f"Alpha MOV Player — {p.name}")
        self.lbl_file.setText(str(p))
        self.lbl_info.setText(info.summary() +
                              (" • audio: ada" if info.has_audio else " • audio: tidak ada"))
        self.sld_seek.blockSignals(True)
        self.sld_seek.setRange(0, max(0, info.frame_count - 1))
        self.sld_seek.setValue(0)
        self.sld_seek.blockSignals(False)
        self._set_controls_enabled(True)
        if self._audio_player is not None:
            self._audio_player.stop()
            self._audio_player.setSource(QUrl.fromLocalFile(str(p)))
            self._audio_player.setPlaybackRate(float(self.cmb_speed.currentData()))
        self.lbl_status.setText(
            "Video terbuka. Tekan Play, lalu ganti preset/checker untuk "
            "memastikan background benar-benar transparan.")
        self._seek(0, keep_playing=False)
        return True

    # ------------------------------------------------------------- playback
    def _start_worker(self, start_frame: int, single_frame: bool = False) -> None:
        if not self.info or not self.ffmpeg:
            return
        self._stop_worker()
        self._generation += 1
        worker = DecodeWorker(
            self.ffmpeg, self.info, start_frame,
            float(self.cmb_speed.currentData()), self._generation,
            single_frame=single_frame, parent=self)
        worker.frame_ready.connect(self._on_frame_ready)
        worker.playback_finished.connect(self._on_playback_finished)
        self._worker = worker
        worker.start()

    def _stop_worker(self) -> None:
        worker = self._worker
        self._worker = None
        self._generation += 1
        if worker is not None:
            worker.request_stop()
            worker.wait(1500)

    def _set_playing(self, playing: bool) -> None:
        self.playing = playing
        self.btn_play.setText("⏸ Pause" if playing else "▶ Play")

    def _toggle_play(self) -> None:
        if not self.info:
            return
        if self.playing:
            self._stop_worker()
            self._set_playing(False)
            if self._audio_player is not None:
                self._audio_player.pause()
            return
        start = self.current_index
        if start >= self.info.frame_count - 1:
            start = 0
        self._set_playing(True)
        self._start_worker(start)
        if self._audio_player is not None and self.info.has_audio:
            self._audio_player.setPosition(
                int(start / self.info.fps * 1000))
            self._audio_player.play()

    def _seek(self, frame_index: int, keep_playing: bool = False) -> None:
        if not self.info:
            return
        frame_index = min(max(0, int(frame_index)), self.info.frame_count - 1)
        self.current_index = frame_index
        if keep_playing:
            self._set_playing(True)
            self._start_worker(frame_index)
            if self._audio_player is not None and self.info.has_audio:
                self._audio_player.setPosition(
                    int(frame_index / self.info.fps * 1000))
                self._audio_player.play()
        else:
            self._set_playing(False)
            if self._audio_player is not None:
                self._audio_player.pause()
                self._audio_player.setPosition(
                    int(frame_index / self.info.fps * 1000))
            self._start_worker(frame_index, single_frame=True)
        self._update_time_label()

    def _step(self, delta: int) -> None:
        if self.info:
            self._seek(self.current_index + delta, keep_playing=False)

    def _on_seek_preview(self, value: int) -> None:
        if self.info and self.sld_seek.isSliderDown():
            self.lbl_time.setText(
                f"{_fmt_time(value / self.info.fps)} / "
                f"{_fmt_time(self.info.duration_s)} • frame {value}")

    def _on_speed_changed(self, _index: int) -> None:
        if self._audio_player is not None:
            self._audio_player.setPlaybackRate(
                float(self.cmb_speed.currentData()))
        if self.playing:
            self._seek(self.current_index, keep_playing=True)

    def _on_volume_changed(self, value: int) -> None:
        if self._audio_output is not None:
            self._audio_output.setVolume(value / 100.0)

    def _on_frame_ready(self, generation: int, index: int, frame) -> None:
        if generation != self._generation or self.info is None:
            return
        self.current_index = index
        self.current_frame = frame
        self.sld_seek.blockSignals(True)
        self.sld_seek.setValue(min(index, self.sld_seek.maximum()))
        self.sld_seek.blockSignals(False)
        self._update_time_label()
        self._render_current()
        self._stats_counter += 1
        if not self.playing or self._stats_counter % 3 == 0:
            self._update_stats()

    def _on_playback_finished(self, generation: int, error: str) -> None:
        if generation != self._generation:
            return
        self._worker = None
        if error:
            self._set_playing(False)
            if self._audio_player is not None:
                self._audio_player.pause()
            self.lbl_status.setText(f"Decode berhenti: {error}")
            return
        if self.playing and self.info:
            if self.chk_loop.isChecked():
                self._seek(0, keep_playing=True)
            else:
                self._set_playing(False)
                if self._audio_player is not None:
                    self._audio_player.pause()
                self.lbl_status.setText("Selesai memutar video.")

    def _update_time_label(self) -> None:
        if not self.info:
            self.lbl_time.setText("00:00.00 / 00:00.00 • frame -")
            return
        self.lbl_time.setText(
            f"{_fmt_time(self.current_index / self.info.fps)} / "
            f"{_fmt_time(self.info.duration_s)} • frame {self.current_index}")

    # --------------------------------------------------------------- render
    def _background(self, width: int, height: int) -> np.ndarray:
        key = (self._preset_id, width, height, self.sld_checker.value(),
               self._custom_color, self._custom_image_name,
               None if self._custom_image is None else self._custom_image.shape)
        if self._bg_cache != key or self._bg_cached is None:
            self._bg_cached = make_background(
                self._preset_id, width, height,
                checker_size=self.sld_checker.value(),
                custom_color=self._custom_color,
                custom_image_rgb=self._custom_image)
            self._bg_cache = key
        return self._bg_cached

    def _render_current(self) -> None:
        frame = self.current_frame
        if frame is None:
            return
        mode = self.cmb_view.currentData()
        h, w = frame.shape[:2]
        composite = composite_over_background(frame, self._background(w, h))
        if mode == "mask":
            self.canvas.set_images(alpha_mask_rgb(frame))
        elif mode == "rgb":
            self.canvas.set_images(frame[:, :, :3].copy())
        elif mode == "split":
            self.canvas.set_images(composite, alpha_mask_rgb(frame),
                                   split=self.sld_split.value() / 100.0)
        else:
            self.canvas.set_images(composite)

    def _update_stats(self) -> None:
        if self.current_frame is None or self.info is None:
            return
        stats = analyze_alpha(self.current_frame, self.info.has_alpha_stream)
        color = LEVEL_COLORS.get(stats.level, "#9aa3ad")
        self.lbl_verdict.setText(stats.verdict)
        self.lbl_verdict.setStyleSheet(
            f"font-size:15px; font-weight:700; color:{color};")
        self.lbl_verdict_detail.setText(stats.verdict_detail)
        for key, value in (("transparent", stats.transparent_pct),
                           ("semi", stats.semi_pct),
                           ("opaque", stats.opaque_pct)):
            bar = self._stat_bars[key]
            bar.setValue(int(round(value * 10)))
            bar.setFormat(f"{value:.1f}%")
        self.lbl_alpha_detail.setText(
            f"Alpha frame {self.current_index}: min {stats.min_alpha} • "
            f"max {stats.max_alpha} • rata-rata {stats.mean_alpha:.1f}/255 • "
            f"sudut {stats.corner_alpha:.1f}/255")

    # --------------------------------------------------------------- preset
    def _select_preset(self, preset_id: str) -> None:
        self._preset_id = preset_id
        btn = self._preset_buttons.get(preset_id)
        if btn is not None and not btn.isChecked():
            btn.setChecked(True)
        if preset_id == "custom_image" and self._custom_image is None:
            self.lbl_status.setText(
                "Preset Gambar Custom aktif, tetapi gambar belum dipilih. "
                "Klik Gambar Background… untuk memilihnya.")
        self._render_current()

    def _pick_custom_color(self) -> None:
        initial = QColor(*self._custom_color)
        color = QColorDialog.getColor(initial, self, "Warna background custom")
        if color.isValid():
            self._custom_color = (color.red(), color.green(), color.blue())
            self._refresh_custom_label()
            self._select_preset("custom_color")

    def _pick_custom_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Pilih gambar background", "",
            "Gambar (*.png *.jpg *.jpeg *.webp *.bmp);;Semua file (*)")
        if path:
            self._load_custom_image(Path(path))

    def _load_custom_image(self, path: Path) -> bool:
        image = QImage(str(path))
        if image.isNull():
            QMessageBox.warning(self, "Gambar tidak bisa dibuka",
                                f"Gagal membaca gambar: {path.name}")
            return False
        # Batasi ukuran sumber agar composite tetap ringan; canvas tetap
        # mengisi frame lewat fit-cover.
        if max(image.width(), image.height()) > 1920:
            image = image.scaled(1920, 1920, Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
        image = image.convertToFormat(QImage.Format.Format_RGB888)
        arr = np.frombuffer(image.bits(), dtype=np.uint8).reshape(
            image.height(), image.bytesPerLine())
        self._custom_image = arr[:, :image.width() * 3].reshape(
            image.height(), image.width(), 3).copy()
        self._custom_image_name = path.name
        self._refresh_custom_label()
        self._select_preset("custom_image")
        self.lbl_status.setText(f"Background gambar custom: {path.name}")
        return True

    def _refresh_custom_label(self) -> None:
        image_name = self._custom_image_name or "belum dipilih"
        self.lbl_custom.setText(
            f"Custom: warna {rgb_to_hex(self._custom_color)} • "
            f"gambar {image_name}")

    # -------------------------------------------------------------- snapshot
    def _save_snapshot(self) -> None:
        if self.current_frame is None or self.info is None:
            return
        mode = self.cmb_view.currentData()
        frame = self.current_frame
        h, w = frame.shape[:2]
        if mode == "mask":
            image_rgb = alpha_mask_rgb(frame)
            suffix = "mask"
        elif mode == "rgb":
            image_rgb = frame[:, :, :3].copy()
            suffix = "rgb"
        else:
            image_rgb = composite_over_background(frame, self._background(w, h))
            suffix = self._preset_id
        default = (f"{self.info.path.stem}_frame_{self.current_index:06d}_"
                   f"{suffix}.png")
        path, _ = QFileDialog.getSaveFileName(
            self, "Simpan snapshot", default, "PNG (*.png)")
        if not path:
            return
        if rgb_to_qimage(image_rgb).save(path, "PNG"):
            self.lbl_status.setText(f"Snapshot tersimpan: {path}")
        else:
            QMessageBox.warning(self, "Snapshot gagal",
                                f"Tidak bisa menyimpan ke {path}")

    # ---------------------------------------------------------------- events
    def _toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key == Qt.Key.Key_Space:
            self._toggle_play()
        elif key == Qt.Key.Key_Left:
            self._step(-10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else -1)
        elif key == Qt.Key.Key_Right:
            self._step(10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1)
        elif key == Qt.Key.Key_F:
            self._toggle_fullscreen()
        elif key == Qt.Key.Key_L:
            self.chk_loop.toggle()
        elif key == Qt.Key.Key_Home and self.info:
            self._seek(0, keep_playing=self.playing)
        elif key == Qt.Key.Key_End and self.info:
            self._seek(self.info.frame_count - 1, keep_playing=False)
        elif key == Qt.Key.Key_Escape and self.isFullScreen():
            self.showNormal()
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: DropEvent) -> None:
        urls = event.mimeData().urls()
        if not urls:
            return
        path = Path(urls[0].toLocalFile())
        if path.suffix.lower() in IMAGE_EXTENSIONS and self.info is not None:
            self._load_custom_image(path)
        else:
            self.open_path(path)
        event.acceptProposedAction()

    def closeEvent(self, event) -> None:
        self._stop_worker()
        if self._audio_player is not None:
            self._audio_player.stop()
        super().closeEvent(event)


def run_player(argv: list[str] | None = None) -> int:
    args = list(sys.argv if argv is None else argv)
    app = QApplication.instance() or QApplication(args)
    app.setStyleSheet(STYLESHEET)
    initial = None
    for arg in args[1:]:
        if not arg.startswith("-") and Path(arg).suffix.lower() in PLAYER_EXTENSIONS:
            initial = arg
            break
    window = AlphaPlayerWindow(initial)
    window.show()
    return app.exec()
