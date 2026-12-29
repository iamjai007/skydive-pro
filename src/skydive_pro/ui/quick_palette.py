"""Spotlight-style Quick Ask Command Palette (Ctrl+Alt+K or System Tray)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from ..models import ExecutionMode


class QuickAskPalette(QWidget):
    """Lightweight floating prompt bar inspired by Freefall's menu-bar popover."""

    submitted = Signal(str, str)  # (task_text, mode_value)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setStyleSheet(
            "QWidget { background: #131620; border: 1.5px solid #F95B34; border-radius: 12px; color: #F2F5FA; }"
            "QLineEdit { background: #0B0D12; border: 1px solid #2A3144; border-radius: 8px; padding: 10px; font-size: 14px; }"
            "QPushButton { background: #F95B34; border: none; border-radius: 8px; padding: 10px 16px; color: white; font-weight: 700; }"
            "QPushButton[kind='ghost'] { background: #1E2434; color: #C9D3E6; padding: 6px 10px; font-size: 12px; }"
            "QLabel { border: none; background: transparent; color: #8D99B2; font-size: 11px; }"
        )
        self.resize(620, 118)
        self._mode = ExecutionMode.DRY_RUN

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(8)

        row = QHBoxLayout()
        self._input = QLineEdit()
        self._input.setPlaceholderText("Quick Ask Skydive Pro... (try: scroll down, next tab, open notepad, or any task)")
        self._input.returnPressed.connect(self._send)
        row.addWidget(self._input, 1)

        go = QPushButton("Run")
        go.clicked.connect(self._send)
        row.addWidget(go)
        root.addLayout(row)

        hint_row = QHBoxLayout()
        self._hint = QLabel("Mode: DRY-RUN · Ctrl+Alt+K toggle · Esc dismiss · Hold Ctrl+Space to talk")
        hint_row.addWidget(self._hint)
        hint_row.addStretch()
        esc_btn = QPushButton("Close")
        esc_btn.setProperty("kind", "ghost")
        esc_btn.clicked.connect(self.hide)
        hint_row.addWidget(esc_btn)
        root.addLayout(hint_row)

    def popup(self, mode: ExecutionMode) -> None:
        self._mode = mode
        self._hint.setText(f"Mode: {mode.value.upper()} · Ctrl+Alt+K toggle · Esc dismiss · Hold Ctrl+Space to talk")
        self.show()
        self.raise_()
        self.activateWindow()
        self._input.setFocus()
        self._input.selectAll()

    def _send(self) -> None:
        text = self._input.text().strip()
        if not text:
            return
        self._input.clear()
        self.hide()
        self.submitted.emit(text, self._mode.value)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(event)
