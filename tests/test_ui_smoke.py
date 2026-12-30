"""Offscreen PySide6 UI smoke tests verifying all windows & tabs construct cleanly."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from skydive_pro.app_notes import AppNotesStore
from skydive_pro.artifacts import ArtifactStore
from skydive_pro.config import AppSettings
from skydive_pro.credentials import CredentialStore
from skydive_pro.models import CompanionState
from skydive_pro.platform.fake_adapter import FakeDesktopAdapter
from skydive_pro.ui.main_window import MainWindow
from skydive_pro.ui.overlay import CompanionOverlay
from skydive_pro.ui.practice_window import PracticeWindow
from skydive_pro.ui.theme import DARK_STYLESHEET


def test_ui_windows_and_tabs_construct(tmp_path):
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(DARK_STYLESHEET)

    pw = PracticeWindow()
    assert pw.read_practice_field() == ""
    pw.practice_field.setText("Hello, Founder Labs")
    assert pw.read_practice_field() == "Hello, Founder Labs"
    assert pw.save_count == 0
    pw.close()

    ov = CompanionOverlay()
    ov.set_state(CompanionState.THINKING, "Testing")
    ov.fly_near(100, 100, "Practice field")
    ov.close()

    win = MainWindow(
        adapter=FakeDesktopAdapter(),
        settings=AppSettings(provider="demo", companion_enabled=False, show_tutorial_on_startup=False),
        credentials=CredentialStore(),
        artifacts=ArtifactStore(base_dir=tmp_path / "runs"),
        notes=AppNotesStore(path=tmp_path / "notes.json"),
    )
    assert win._tabs.count() == 4
    win.close()

    from skydive_pro.ui.tutorial_dialog import TutorialDialog

    dlg = TutorialDialog(show_on_startup=True)
    assert dlg._stack.count() == 5
    dlg._go_next()
    assert dlg._stack.currentIndex() == 1
    assert dlg._try_demo_btn.isHidden() is False
    dlg.close()
