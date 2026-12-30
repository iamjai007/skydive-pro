"""Floating on-screen Companion Overlay (Freefall-inspired visual indicator + Guide ink)."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QWidget

from ..models import CompanionState

_STATE_COLORS: dict[CompanionState, str] = {
    CompanionState.IDLE: "#64748B",
    CompanionState.LISTENING: "#F95B34",
    CompanionState.THINKING: "#6366F1",
    CompanionState.WORKING: "#0EA5E9",
    CompanionState.PAUSED: "#F59E0B",
    CompanionState.ERROR: "#EF4444",
    CompanionState.DONE: "#22C55E",
}


class CompanionOverlay(QWidget):
    """Compact always-on-top status pill & target beacon with one-click Stop."""

    def __init__(self, on_stop_clicked=None, parent=None) -> None:
        super().__init__(parent)
        self._on_stop = on_stop_clicked
        self._state = CompanionState.IDLE
        self._pulse = 0
        self._drag_offset: QPoint | None = None
        self._user_moved = False
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedHeight(40)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setToolTip("Drag anywhere to move · Click Stop (or press Esc twice) to halt")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(34, 6, 10, 6)
        layout.setSpacing(8)

        self._label = QLabel("Idle · Esc×2 Stop")
        self._label.setStyleSheet("color: #F4F7FC; font-weight: 600; font-size: 12px; background: transparent;")
        # Let drags initiated on the label text pass straight through to the pill widget
        self._label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(self._label)

        self._stop_btn = QPushButton("Stop")
        self._stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._stop_btn.setFixedHeight(24)
        self._stop_btn.setStyleSheet(
            "QPushButton { background: #DC2626; color: white; border: none; border-radius: 6px; padding: 0 10px; font-size: 11px; font-weight: 700; }"
            "QPushButton:hover { background: #EF4444; }"
        )
        self._stop_btn.clicked.connect(lambda: self._on_stop() if self._on_stop else None)
        layout.addWidget(self._stop_btn)

        self._timer = QTimer(self)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

        self.resize(260, 40)
        self.move(28, 28)

    def _tick(self) -> None:
        if self._state in (CompanionState.LISTENING, CompanionState.THINKING, CompanionState.WORKING):
            self._pulse = (self._pulse + 1) % 8
            self.update()

    def set_state(self, state: CompanionState, message: str = "") -> None:
        self._state = state
        txt = message.strip()[:36] if message else state.value.title()
        self._label.setText(f"{state.value.title()}: {txt}" if message else state.value.title())
        self.adjustSize()
        self.setFixedHeight(40)
        self.update()

    def fly_near(self, screen_x: int, screen_y: int, label: str = "") -> None:
        if label:
            self._label.setText(f"Target: {label[:28]}")
            self.adjustSize()
            self.setFixedHeight(40)
        # Keep user's chosen spot if they dragged the pill manually
        if not self._user_moved:
            self.move(self._clamp_to_screen(QPoint(max(8, screen_x + 14), max(8, screen_y + 14))))
        self.update()

    def _clamp_to_screen(self, pos: QPoint) -> QPoint:
        screen = QApplication.primaryScreen()
        if screen is None:
            return pos
        geo = screen.virtualGeometry()
        x = max(geo.left(), min(geo.right() - self.width(), pos.x()))
        y = max(geo.top(), min(geo.bottom() - self.height(), pos.y()))
        return QPoint(x, y)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            target = event.globalPosition().toPoint() - self._drag_offset
            self.move(self._clamp_to_screen(target))
            self._user_moved = True
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._drag_offset is not None:
            self._drag_offset = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Translucent dark pill background
        p.setBrush(QColor(15, 17, 23, 232))
        accent = QColor(_STATE_COLORS.get(self._state, "#64748B"))
        p.setPen(QPen(accent, 1.5))
        p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 19, 19)

        # Animated pulsing beacon dot
        cx, cy = 18, self.height() // 2
        if self._state in (CompanionState.LISTENING, CompanionState.THINKING, CompanionState.WORKING):
            ring = QColor(accent)
            ring.setAlpha(max(20, 140 - self._pulse * 15))
            p.setBrush(ring)
            p.setPen(Qt.PenStyle.NoPen)
            r = 6 + self._pulse
            p.drawEllipse(QPoint(cx, cy), r, r)

        p.setBrush(accent)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPoint(cx, cy), 5, 5)
