"""Full-screen transparent click-through Guide Ink overlay (Freefall flagship feature!).

Draws glowing target circles, pulsing rings, highlight rectangles, directional arrows,
and crisp floating callout badges DIRECTLY over the real target window on the desktop
without blocking mouse clicks or stealing keyboard focus!
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QApplication, QWidget

from ..models import GuideAnnotation, GuideAnnotationKind, WindowGeometry


class GuideInkOverlay(QWidget):
    """Click-through transparent overlay rendering Guide annotations on live windows."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._annotations: list[tuple[GuideAnnotation, WindowGeometry]] = []
        self._phase = 0
        self._pulse_timer = QTimer(self)
        self._pulse_timer.setInterval(90)
        self._pulse_timer.timeout.connect(self._tick)

        self._fade_timer = QTimer(self)
        self._fade_timer.setSingleShot(True)
        self._fade_timer.timeout.connect(self.clear_annotations)

    def _fit_virtual_screen(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is not None:
            geo = screen.virtualGeometry()
            self.setGeometry(geo)

    def _tick(self) -> None:
        self._phase = (self._phase + 1) % 12
        self.update()

    def show_annotation(self, ann: GuideAnnotation, target_geom: WindowGeometry, duration_ms: int = 6500) -> None:
        self._fit_virtual_screen()
        self._annotations = [(ann, target_geom)]
        if not self._pulse_timer.isActive():
            self._pulse_timer.start()
        self._fade_timer.start(duration_ms)
        self.show()
        self.raise_()
        self.update()

    def clear_annotations(self) -> None:
        self._annotations.clear()
        self._pulse_timer.stop()
        self._fade_timer.stop()
        self.hide()

    def _to_overlay_pt(self, nx: float, ny: float, geom: WindowGeometry) -> QPointF:
        ox, oy = self.geometry().x(), self.geometry().y()
        sx = geom.client_left + nx * geom.client_width
        sy = geom.client_top + ny * geom.client_height
        # Convert native screen coords to logical Qt coords when DPI scale != 1
        dpr = self.devicePixelRatioF() or 1.0
        return QPointF((sx - ox) / dpr if dpr > 1.0 and geom.dpi_scale > 1.0 else (sx - ox),
                       (sy - oy) / dpr if dpr > 1.0 and geom.dpi_scale > 1.0 else (sy - oy))

    def paintEvent(self, _event) -> None:
        if not self._annotations:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        pulse_grow = math.sin(self._phase / 12.0 * math.tau) * 6.0
        emerald = QColor("#22C55E")
        vermilion = QColor("#F95B34")

        for ann, geom in self._annotations:
            pt = self._to_overlay_pt(ann.x, ann.y, geom)
            rad = max(24.0, ann.radius * min(geom.client_width, geom.client_height))

            if ann.kind == GuideAnnotationKind.CIRCLE or ann.kind == GuideAnnotationKind.POINT:
                glow = QColor(emerald)
                glow.setAlpha(45)
                p.setBrush(glow)
                p.setPen(QPen(emerald, 3.0))
                p.drawEllipse(pt, rad + pulse_grow, rad + pulse_grow)
                p.setBrush(vermilion)
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(pt, 6, 6)
            elif ann.kind == GuideAnnotationKind.HIGHLIGHT:
                rect = QRectF(pt.x() - rad * 1.8, pt.y() - rad * 0.75, rad * 3.6, rad * 1.5)
                glow = QColor(emerald)
                glow.setAlpha(40)
                p.setBrush(glow)
                p.setPen(QPen(emerald, 3.0, Qt.PenStyle.DashLine))
                p.drawRoundedRect(rect, 10, 10)
            elif ann.kind == GuideAnnotationKind.ARROW and ann.x2 is not None and ann.y2 is not None:
                pt2 = self._to_overlay_pt(ann.x2, ann.y2, geom)
                p.setPen(QPen(vermilion, 3.5))
                p.drawLine(pt, pt2)
                angle = math.atan2(pt2.y() - pt.y(), pt2.x() - pt.x())
                ah = 14.0
                p1 = QPointF(pt2.x() - ah * math.cos(angle - 0.5), pt2.y() - ah * math.sin(angle - 0.5))
                p2 = QPointF(pt2.x() - ah * math.cos(angle + 0.5), pt2.y() - ah * math.sin(angle + 0.5))
                p.setBrush(vermilion)
                p.drawPolygon(QPolygonF([pt2, p1, p2]))

            if ann.label:
                lbl = f"GUIDE · {ann.label[:42]}"
                font = QFont("Segoe UI", 10, QFont.Weight.Bold)
                p.setFont(font)
                fm = p.fontMetrics()
                tw = fm.horizontalAdvance(lbl) + 20
                th = fm.height() + 10
                bx = max(10.0, pt.x() - tw / 2.0)
                by = max(10.0, pt.y() - rad - th - 14.0)
                pill = QRectF(bx, by, tw, th)
                p.setBrush(QColor(15, 17, 23, 238))
                p.setPen(QPen(emerald, 1.5))
                p.drawRoundedRect(pill, 8, 8)
                p.setPen(QColor("#ECFDF5"))
                p.drawText(pill, Qt.AlignmentFlag.AlignCenter, lbl)
