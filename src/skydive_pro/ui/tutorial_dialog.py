"""Interactive 5-step Welcome & Quick-Start Tutorial Dialog for Skydive Pro."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)


def _step_card(badge: str, title: str, body_html: str) -> QWidget:
    page = QWidget()
    lay = QVBoxLayout(page)
    lay.setContentsMargins(6, 4, 6, 4)
    lay.setSpacing(12)

    b = QLabel(badge)
    b.setProperty("badge", "info")
    b.setAlignment(Qt.AlignmentFlag.AlignCenter)
    b.setFixedWidth(130)
    lay.addWidget(b)

    t = QLabel(title)
    t.setStyleSheet("font-size: 20px; font-weight: 800; color: #FFFFFF;")
    t.setWordWrap(True)
    lay.addWidget(t)

    card = QFrame()
    card.setProperty("card", True)
    cl = QVBoxLayout(card)
    cl.setContentsMargins(16, 14, 16, 14)
    body = QLabel(body_html)
    body.setWordWrap(True)
    body.setStyleSheet("font-size: 13.5px; line-height: 1.5; color: #DCE4F2; border: none; background: transparent;")
    body.setTextFormat(Qt.TextFormat.RichText)
    cl.addWidget(body)
    lay.addWidget(card, 1)
    return page


class TutorialDialog(QDialog):
    """Friendly step-by-step walkthrough explaining every window, mode, and free AI option."""

    def __init__(
        self,
        *,
        show_on_startup: bool = True,
        on_try_demo=None,
        on_open_free_setup=None,
        on_startup_pref_changed=None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Skydive Pro — Quick Start Tutorial")
        self.resize(680, 480)
        self._on_try_demo = on_try_demo
        self._on_open_free_setup = on_open_free_setup
        self._on_pref = on_startup_pref_changed

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(12)

        self._stack = QStackedWidget()
        self._stack.addWidget(
            _step_card(
                "STEP 1 OF 5",
                "Welcome! What are the 3 windows?",
                "<ul>"
                "<li><b>1. Skydive Pro (Main Window):</b> Where you type or speak tasks, pick the target app, choose the mode, approve actions, and inspect history.</li><br>"
                "<li><b>2. Practice Window (the small dark window):</b> A <b>safe fake sandbox</b> with a blank text field and a local Save button. It lets you test Skydive Pro freely without touching your real files, browser, or apps! <i>(You can close it anytime — reopen via 'Open Practice Window'.)</i></li><br>"
                "<li><b>3. Floating Companion Pill (tiny pill with Stop):</b> Stays on top so you always see what Skydive Pro is doing (Idle, Listening, Thinking, Working, Paused, Done) with a one-click <b>Stop</b> button.</li>"
                "</ul>",
            )
        )
        self._stack.addWidget(
            _step_card(
                "STEP 2 OF 5",
                "Try your first 10-second run (no API key needed)",
                "Skydive Pro comes with a built-in <b>Offline Demo</b> model so you can watch the full loop immediately:<br><br>"
                "<ol>"
                "<li>Make sure <b>Skydive Pro Practice Window</b> is selected in <b>Target Window</b>.</li>"
                "<li>Click the <b>Practice Demo</b> pill under the task bar (or click <b>Load Practice Demo</b> below).</li>"
                "<li>Click <b>Run Task</b>.</li>"
                "<li>When the amber <b>Single-Use Approval</b> card pops up, notice the crosshair preview! Click <b>Approve Once (Alt+A)</b> for each step.</li>"
                "<li>Watch it type <code>Hello, Founder Labs</code>, verify it automatically, and stop with <b>Save untouched (0 saves)</b>!</li>"
                "</ol>",
            )
        )
        self._stack.addWidget(
            _step_card(
                "STEP 3 OF 5",
                "Pick the right mode for any app",
                "<ul>"
                "<li><b>Dry-run</b> <i>(safest default)</i>: Plans the step and shows where it would click — posts <b>zero</b> input.</li><br>"
                "<li><b>Guide</b>: Draws a glowing pulsing circle &amp; label directly over the real window so <i>you</i> click — never touches your mouse.</li><br>"
                "<li><b>Background</b>: Works inside standard/Qt apps (like the Practice Window) while keeping your real mouse cursor free!</li><br>"
                "<li><b>Drive</b> <i>(turn on in Settings first)</i>: Uses your real mouse &amp; keyboard — <b>best for Chrome, Edge, Notepad, and complex apps</b>. Moving your mouse pauses it immediately.</li>"
                "</ul>",
            )
        )
        self._stack.addWidget(
            _step_card(
                "STEP 4 OF 5",
                "Connect a Free AI Model ($0 — No Card Needed)",
                "To control <b>real apps &amp; browsers</b> (not just the Practice Demo), pick any free option in <b>Settings → Quick Free AI Setup</b>:<br><br>"
                "<ul>"
                "<li><b>Gemini Free Key ($0):</b> Get a free key at <code>aistudio.google.com/apikey</code> (no card) and paste into Settings → API Key. <i>(Your Google AI Pro plan also gives ~$10/mo claimable credits at aistudio.google.com!)</i></li><br>"
                "<li><b>OpenRouter Free (No Card):</b> Sign up at <code>openrouter.ai/keys</code>; Skydive Pro defaults to <code>openrouter/free</code> automatically.</li><br>"
                "<li><b>Local Ollama (Unlimited &amp; Offline):</b> Run <code>ollama pull qwen2.5vl:3b</code> once, then click <b>Use Local Ollama</b> — 100% private, zero key!</li>"
                "</ul>",
            )
        )
        self._stack.addWidget(
            _step_card(
                "STEP 5 OF 5",
                "Shortcuts & Safety Controls",
                "<ul>"
                "<li><b><code>Esc</code> twice (&lt;1s):</b> Global Emergency Stop — halts everything immediately from any app!</li>"
                "<li><b><code>Ctrl+Alt+K</code>:</b> Open/hide the floating <b>Quick Ask</b> command bar.</li>"
                "<li><b><code>Ctrl+Shift+Space</code>:</b> Hold to talk (Push-to-Talk voice command; enable global hotkeys in Settings).</li>"
                "<li><b><code>Alt+A</code> / <code>Alt+R</code>:</b> Approve Once / Reject when the Approval Card appears.</li>"
                "<li><b>Instant commands (no AI key needed):</b> <code>open youtube.com</code>, <code>open calculator</code>, <code>open notepad</code>, <code>scroll down 4</code>, <code>next tab</code>, <code>zoom in</code>.</li>"
                "<li><b>Strict vs Power User:</b> Settings → <b>Safety Profile</b> lets you switch from hard-blocking sensitive actions to <b>Power User (Confirm All)</b> with an explicit high-risk checkbox per step.</li>"
                "</ul>",
            )
        )
        root.addWidget(self._stack, 1)

        # Quick action strip on steps 2 & 4
        action_row = QHBoxLayout()
        self._try_demo_btn = QPushButton("Load Practice Demo")
        self._try_demo_btn.setProperty("role", "approve")
        self._try_demo_btn.clicked.connect(self._handle_try_demo)
        action_row.addWidget(self._try_demo_btn)

        self._free_setup_btn = QPushButton("Open Free AI Setup")
        self._free_setup_btn.setProperty("role", "primary")
        self._free_setup_btn.clicked.connect(self._handle_free_setup)
        action_row.addWidget(self._free_setup_btn)
        action_row.addStretch()
        root.addLayout(action_row)

        # Footer navigation
        foot = QHBoxLayout()
        self._startup_chk = QCheckBox("Show this tutorial on startup")
        self._startup_chk.setChecked(show_on_startup)
        self._startup_chk.toggled.connect(self._handle_pref)
        foot.addWidget(self._startup_chk)
        foot.addStretch()

        self._prev_btn = QPushButton("Back")
        self._prev_btn.clicked.connect(self._go_prev)
        foot.addWidget(self._prev_btn)

        self._next_btn = QPushButton("Next")
        self._next_btn.setProperty("role", "primary")
        self._next_btn.clicked.connect(self._go_next)
        foot.addWidget(self._next_btn)
        root.addLayout(foot)

        self._sync_nav()

    def _sync_nav(self) -> None:
        i = self._stack.currentIndex()
        last = self._stack.count() - 1
        self._prev_btn.setEnabled(i > 0)
        self._next_btn.setText("Finish" if i == last else "Next")
        self._try_demo_btn.setVisible(i == 1)
        self._free_setup_btn.setVisible(i == 3)

    def _go_prev(self) -> None:
        i = self._stack.currentIndex()
        if i > 0:
            self._stack.setCurrentIndex(i - 1)
            self._sync_nav()

    def _go_next(self) -> None:
        i = self._stack.currentIndex()
        if i < self._stack.count() - 1:
            self._stack.setCurrentIndex(i + 1)
            self._sync_nav()
        else:
            self.accept()

    def _handle_try_demo(self) -> None:
        if self._on_try_demo:
            self._on_try_demo()
        self.accept()

    def _handle_free_setup(self) -> None:
        if self._on_open_free_setup:
            self._on_open_free_setup()
        self.accept()

    def _handle_pref(self, checked: bool) -> None:
        if self._on_pref:
            self._on_pref(checked)
