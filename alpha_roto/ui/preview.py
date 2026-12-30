"""Widget preview: zoom roda mouse, pan drag, split-view, eyedropper."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPen, QPixmap, QWheelEvent
from PySide6.QtWidgets import QWidget


def rgb_to_qimage(img: np.ndarray) -> QImage:
    h, w = img.shape[:2]
    return QImage(img.data, w, h, img.strides[0], QImage.Format.Format_RGB888).copy()


class PreviewWidget(QWidget):
    color_picked = Signal(int, int, int)  # r, g, b dari frame original

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(420, 300)
        self.setMouseTracking(True)
        self._original: np.ndarray | None = None   # RGB
        self._processed: np.ndarray | None = None  # RGB hasil mode preview
        self.split = 0.5          # 0..1 posisi garis split (kiri original)
        self.split_enabled = False
        self.eyedropper = False
        self._scale = 1.0
        self._offset = QPointF(0, 0)
        self._fit = True
        self._drag_start: QPointF | None = None
        self._offset_start = QPointF(0, 0)

    # -- data -------------------------------------------------------------
    def set_images(self, original_rgb: np.ndarray | None,
                   processed_rgb: np.ndarray | None) -> None:
        self._original = original_rgb
        self._processed = processed_rgb
        self.update()

    def reset_view(self) -> None:
        self._fit = True
        self._scale = 1.0
        self._offset = QPointF(0, 0)
        self.update()

    # -- geometri ---------------------------------------------------------
    def _image_rect(self) -> tuple[float, float, float, float]:
        img = self._processed if self._processed is not None else self._original
        if img is None:
            return 0, 0, self.width(), self.height()
        ih, iw = img.shape[:2]
        if self._fit:
            s = min(self.width() / iw, self.height() / ih)
            w, h = iw * s, ih * s
            return (self.width() - w) / 2, (self.height() - h) / 2, w, h
        w, h = iw * self._scale, ih * self._scale
        return self._offset.x(), self._offset.y(), w, h

    def _to_image(self, pos: QPointF) -> tuple[int, int] | None:
        if self._original is None:
            return None
        x, y, w, h = self._image_rect()
        ih, iw = self._original.shape[:2]
        ix = int((pos.x() - x) / w * iw)
        iy = int((pos.y() - y) / h * ih)
        if 0 <= ix < iw and 0 <= iy < ih:
            return ix, iy
        return None

    # -- events -----------------------------------------------------------
    def wheelEvent(self, event: QWheelEvent) -> None:
        if self._original is None:
            return
        x, y, w, _h = self._image_rect()
        ih, iw = self._original.shape[:2]
        cur_scale = w / iw
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        new_scale = min(max(cur_scale * factor, 0.05), 40.0)
        pos = event.position()
        # Jaga titik di bawah kursor tetap di tempat.
        self._offset = QPointF(pos.x() - (pos.x() - x) * new_scale / cur_scale,
                               pos.y() - (pos.y() - y) * new_scale / cur_scale)
        self._scale = new_scale
        self._fit = False
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self.eyedropper:
                pt = self._to_image(event.position())
                if pt and self._original is not None:
                    r, g, b = self._original[pt[1], pt[0]]
                    self.color_picked.emit(int(r), int(g), int(b))
                return
            self._drag_start = event.position()
            x, y, _w, _h = self._image_rect()
            self._offset_start = QPointF(x, y)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_start is not None and not self.eyedropper:
            delta = event.position() - self._drag_start
            self._offset = self._offset_start + delta
            if self._original is not None:
                _x, _y, w, _h = self._image_rect()
                self._scale = w / self._original.shape[1]
            self._fit = False
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_start = None

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        self.reset_view()

    # -- paint ------------------------------------------------------------
    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#101215"))
        img = self._processed if self._processed is not None else self._original
        if img is None:
            painter.setPen(QColor("#9aa3ad"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                             "Seret video ke sini atau klik Tambah Video\n"
                             "Preview: roda mouse = zoom • drag = pan • klik ganda = reset")
            return
        x, y, w, h = self._image_rect()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, w < img.shape[1])
        pix = QPixmap.fromImage(rgb_to_qimage(img))
        painter.drawPixmap(int(x), int(y), int(w), int(h), pix)
        if self.split_enabled and self._original is not None and self._processed is not None:
            split_x = x + w * self.split
            painter.save()
            painter.setClipRect(int(x), int(y), int(split_x - x), int(h))
            orig = QPixmap.fromImage(rgb_to_qimage(self._original))
            painter.drawPixmap(int(x), int(y), int(w), int(h), orig)
            painter.restore()
            painter.setPen(QPen(QColor("#2f7cf6"), 2))
            painter.drawLine(int(split_x), int(y), int(split_x), int(y + h))
            painter.setPen(QColor("#ffffff"))
            painter.drawText(int(x) + 8, int(y) + 18, "Original")
            painter.drawText(int(x + w) - 70, int(y) + 18, "Hasil")
        if self.eyedropper:
            painter.setPen(QColor("#ffd54d"))
            painter.drawText(10, 20, "Eyedropper aktif — klik warna background pada preview")
