"""Interactive capture preview canvas with drag-to-crop, privacy masking, and click markers."""

from __future__ import annotations

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from ..models import CropRect, GuideAnnotation, GuideAnnotationKind, MaskRect


def pil_to_qpixmap(img: Image.Image) -> QPixmap:
    rgb = img.convert("RGB")
    data = rgb.tobytes("raw", "RGB")
    qimg = QImage(data, rgb.width, rgb.height, rgb.width * 3, QImage.Format.Format_RGB888).copy()
    return QPixmap.fromImage(qimg)


class ImageCanvas(QWidget):
    """Displays window captures with interactive Crop/Mask drawing and click target markers."""

    mask_added = Signal(object)  # emits MaskRect
    crop_changed = Signal(object)  # emits CropRect

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumSize(320, 220)
        self._pixmap: QPixmap | None = None
        self._draw_mode: str = "none"  # "none" | "mask" | "crop"
        self._drag_start: QPointF | None = None
        self._drag_cur: QPointF | None = None
        self._masks: list[MaskRect] = []
        self._crop: CropRect = CropRect()
        self._click_marker: tuple[float, float, str] | None = None
        self._annotation: GuideAnnotation | None = None
        self._placeholder = "Select a window and click Preview to inspect outgoing client-area capture."

    def set_draw_mode(self, mode: str) -> None:
        self._draw_mode = mode if mode in ("none", "mask", "crop") else "none"
        self.setCursor(Qt.CursorShape.CrossCursor if self._draw_mode != "none" else Qt.CursorShape.ArrowCursor)

    def set_placeholder(self, text: str) -> None:
        self._placeholder = text
        self.update()

    def set_image(self, image: Image.Image | None) -> None:
        self._pixmap = pil_to_qpixmap(image) if image is not None else None
        self.update()

    def set_masks(self, masks: list[MaskRect]) -> None:
        self._masks = list(masks)
        self.update()

    def set_crop(self, crop: CropRect) -> None:
        self._crop = crop
        self.update()

    def set_click_marker(self, x: float | None, y: float | None, label: str = "") -> None:
        self._click_marker = (x, y, label) if (x is not None and y is not None) else None
        self.update()

    def set_guide_annotation(self, ann: GuideAnnotation | None) -> None:
        self._annotation = ann
        self.update()

    def _target_rect(self) -> QRectF:
        if not self._pixmap or self._pixmap.isNull():
            return QRectF()
        pw, ph = self._pixmap.width(), self._pixmap.height()
        ww, wh = max(1, self.width() - 12), max(1, self.height() - 12)
        scale = min(ww / pw, wh / ph)
        rw, rh = pw * scale, ph * scale
        rx = (self.width() - rw) / 2.0
        ry = (self.height() - rh) / 2.0
        return QRectF(rx, ry, rw, rh)

    def _to_norm(self, pt: QPointF) -> tuple[float, float] | None:
        tr = self._target_rect()
        if tr.isEmpty():
            return None
        nx = max(0.0, min(1.0, (pt.x() - tr.left()) / tr.width()))
        ny = max(0.0, min(1.0, (pt.y() - tr.top()) / tr.height()))
        return nx, ny

    def mousePressEvent(self, event) -> None:
        if self._draw_mode != "none" and event.button() == Qt.MouseButton.LeftButton and self._pixmap:
            self._drag_start = event.position()
            self._drag_cur = event.position()
            self.update()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_start is not None:
            self._drag_cur = event.position()
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        if self._drag_start is not None and self._drag_cur is not None:
            a = self._to_norm(self._drag_start)
            b = self._to_norm(self._drag_cur)
            self._drag_start = None
            self._drag_cur = None
            if a and b:
                x1, x2 = min(a[0], b[0]), max(a[0], b[0])
                y1, y2 = min(a[1], b[1]), max(a[1], b[1])
                if (x2 - x1) >= 0.02 and (y2 - y1) >= 0.02:
                    if self._draw_mode == "mask":
                        mr = MaskRect(x1=round(x1, 4), y1=round(y1, 4), x2=round(x2, 4), y2=round(y2, 4), source="user")
                        self._masks.append(mr)
                        self.mask_added.emit(mr)
                    elif self._draw_mode == "crop":
                        cr = CropRect(x1=round(x1, 4), y1=round(y1, 4), x2=round(x2, 4), y2=round(y2, 4))
                        self._crop = cr
                        self.crop_changed.emit(cr)
            self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#0B0D12"))
        p.setPen(QPen(QColor("#222736"), 1))
        p.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 8, 8)

        if not self._pixmap:
            p.setPen(QColor("#75829B"))
            p.drawText(self.rect().adjusted(16, 16, -16, -16), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self._placeholder)
            return

        tr = self._target_rect()
        p.drawPixmap(tr.toRect(), self._pixmap)

        # Draw existing privacy mask rectangles
        for mr in self._masks:
            r = QRectF(
                tr.left() + mr.x1 * tr.width(),
                tr.top() + mr.y1 * tr.height(),
                (mr.x2 - mr.x1) * tr.width(),
                (mr.y2 - mr.y1) * tr.height(),
            )
            p.fillRect(r, QColor(0, 0, 0, 240))
            p.setPen(QPen(QColor("#F95B34"), 1, Qt.PenStyle.DashLine))
            p.drawRect(r)

        # Draw active crop outline if sub-cropped
        if not (self._crop.x1 == 0.0 and self._crop.y1 == 0.0 and self._crop.x2 == 1.0 and self._crop.y2 == 1.0):
            cr = QRectF(
                tr.left() + self._crop.x1 * tr.width(),
                tr.top() + self._crop.y1 * tr.height(),
                (self._crop.x2 - self._crop.x1) * tr.width(),
                (self._crop.y2 - self._crop.y1) * tr.height(),
            )
            p.setPen(QPen(QColor("#6366F1"), 2, Qt.PenStyle.DashLine))
            p.drawRect(cr)

        # Draw click marker crosshair for approval verification
        if self._click_marker:
            nx, ny, lbl = self._click_marker
            px = tr.left() + nx * tr.width()
            py = tr.top() + ny * tr.height()
            p.setPen(QPen(QColor("#F59E0B"), 2.5))
            p.setBrush(QColor(245, 158, 11, 60))
            p.drawEllipse(QPointF(px, py), 14, 14)
            p.setBrush(QColor("#F95B34"))
            p.drawEllipse(QPointF(px, py), 4, 4)
            if lbl:
                p.setPen(QColor("#FFFFFF"))
                p.drawText(QPointF(px + 18, py + 4), lbl[:32])

        # Draw Guide mode annotation
        if self._annotation:
            a = self._annotation
            px = tr.left() + a.x * tr.width()
            py = tr.top() + a.y * tr.height()
            rad = a.radius * min(tr.width(), tr.height())
            p.setPen(QPen(QColor("#22C55E"), 2.5))
            p.setBrush(QColor(34, 197, 94, 45))
            if a.kind == GuideAnnotationKind.CIRCLE:
                p.drawEllipse(QPointF(px, py), rad, rad)
            else:
                p.drawRoundedRect(QRectF(px - rad * 1.4, py - rad * 0.7, rad * 2.8, rad * 1.4), 6, 6)
            if a.label:
                p.setPen(QColor("#4ADE80"))
                p.drawText(QPointF(px - rad, py - rad - 6), f"GUIDE: {a.label[:32]}")

        # Active drag rubber-band
        if self._drag_start is not None and self._drag_cur is not None:
            drag_rect = QRectF(self._drag_start, self._drag_cur).normalized()
            col = QColor("#F95B34") if self._draw_mode == "mask" else QColor("#6366F1")
            p.setPen(QPen(col, 2, Qt.PenStyle.DashLine))
            p.setBrush(QColor(col.red(), col.green(), col.blue(), 45))
            p.drawRect(drag_rect)
