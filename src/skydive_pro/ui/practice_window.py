"""Built-in Practice Window (Founder Labs rule #11 & First-Run test target).

Contains:
- Blank single-line text field ("Practice field")
- Local Save button (never writes destructively or contacts network)
- Multi-line notes box, optional checkbox, and clear deterministic readback hook
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class PracticeWindow(QWidget):
    """Safe sandbox window for end-to-end verification runs."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Skydive Pro Practice Window")
        self.resize(560, 410)
        self._save_count = 0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        title = QLabel("Practice Window")
        title.setProperty("role", "title")
        layout.addWidget(title)

        sub = QLabel(
            "<b>What is this small window?</b> It is a safe fake sandbox so you can test Skydive Pro without touching "
            "your real files, browser, or apps. Close it anytime or reopen via <b>Open Practice Window</b>.<br><br>"
            "<i>Try: \"Click the blank practice field. Type Hello, Founder Labs exactly once. Verify the text and stop. Leave Save untouched.\"</i>"
        )
        sub.setTextFormat(Qt.TextFormat.RichText)
        sub.setProperty("role", "muted")
        sub.setWordWrap(True)
        layout.addWidget(sub)

        lbl = QLabel("Practice field")
        lbl.setStyleSheet("font-weight: 600; color: #D7E0F0;")
        layout.addWidget(lbl)

        self.practice_field = QLineEdit()
        self.practice_field.setObjectName("practice_field")
        self.practice_field.setPlaceholderText("Blank practice field — waiting for approved input...")
        self.practice_field.setMinimumHeight(40)
        self.practice_field.setStyleSheet("font-size: 15px;")
        layout.addWidget(self.practice_field)

        btn_row = QHBoxLayout()
        self.save_button = QPushButton("Save")
        self.save_button.setObjectName("practice_save_button")
        self.save_button.setMinimumWidth(110)
        self.save_button.clicked.connect(self._on_save)
        btn_row.addWidget(self.save_button)

        self.clear_button = QPushButton("Clear Field")
        self.clear_button.clicked.connect(self._on_clear)
        btn_row.addWidget(self.clear_button)
        btn_row.addStretch()

        self.status_label = QLabel("Save untouched · 0 saves")
        self.status_label.setProperty("badge", "info")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        btn_row.addWidget(self.status_label)
        layout.addLayout(btn_row)

        notes_lbl = QLabel("Scratch notes (optional multi-line target)")
        notes_lbl.setProperty("role", "section")
        layout.addWidget(notes_lbl)

        self.notes_box = QPlainTextEdit()
        self.notes_box.setPlaceholderText("Optional multi-line sandbox area...")
        layout.addWidget(self.notes_box)

        self.checkbox = QCheckBox("Sample toggle control (safe local checkbox)")
        layout.addWidget(self.checkbox)

        # Start with the Practice field unfocused so the first click produces a visible focus ring
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.practice_field.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setFocus()

    def _on_save(self) -> None:
        self._save_count += 1
        self.status_label.setText(f"Saved locally ({self._save_count})")
        self.status_label.setProperty("badge", "ready")
        self.status_label.style().polish(self.status_label)

    def _on_clear(self) -> None:
        self.practice_field.clear()
        self.notes_box.clear()
        self._save_count = 0
        self.status_label.setText("Save untouched · 0 saves")
        self.status_label.setProperty("badge", "info")
        self.status_label.style().polish(self.status_label)

    def read_practice_field(self) -> str:
        """Deterministic readback hook for StepVerifier."""
        return self.practice_field.text()

    @property
    def save_count(self) -> int:
        return self._save_count
