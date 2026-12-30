"""Human-simulated end-to-end acceptance tests covering ALL core & Beyond-Skydive features."""

import json
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from skydive_pro.app_notes import AppNotesStore
from skydive_pro.artifacts import ArtifactStore
from skydive_pro.config import AppSettings
from skydive_pro.credentials import CredentialStore
from skydive_pro.executor import StepExecutor
from skydive_pro.models import ActionProposal, ActionType, CropRect, ExecutionMode, UIElementInfo, WindowGeometry
from skydive_pro.platform.fake_adapter import FakeDesktopAdapter
from skydive_pro.policy import ApprovalRegistry
from skydive_pro.ui.main_window import MainWindow
from skydive_pro.ui.theme import DARK_STYLESHEET
from skydive_pro.workflows import WorkflowStore, WorkflowTemplate


def test_workflow_store_builtins_save_and_delete(tmp_path):
    store = WorkflowStore(path=tmp_path / "workflows.json")
    all_wf = store.list_all()
    assert len(all_wf) >= 5
    assert any(w.name == "Practice Demo" for w in all_wf)

    ok, _ = store.save_workflow(
        WorkflowTemplate(name="My Reader", task_template="scroll down 5", suggested_mode=ExecutionMode.DRY_RUN)
    )
    assert ok is True
    assert any(w.name == "My Reader" for w in store.list_all())
    assert store.delete_workflow("My Reader") is True
    assert not any(w.name == "My Reader" for w in store.list_all())


def test_smart_element_snap_corrects_near_miss_click():
    ad = FakeDesktopAdapter()
    reg = ApprovalRegistry()
    ex = StepExecutor(ad, reg)

    geom = WindowGeometry(
        hwnd=ad._hwnd, title="Practice", process_name="SkydiveProPractice.exe", pid=ad._pid,
        client_left=100, client_top=80, client_width=640, client_height=420, dpi_scale=1.0,
    )
    img, _, _ = ad.capture_client_area(ad._hwnd)
    from skydive_pro.capture import CapturedFrame

    # Element #1 bbox is (40, 100, 600, 152), center=(320, 126)
    elem = UIElementInfo(
        element_id=1, control_type="Edit", name="Practice field", automation_id="practice_input",
        is_password=False, is_enabled=True, left=40, top=100, right=600, bottom=152,
    )
    frame = CapturedFrame(
        raw_image=img, outgoing_image=img, geometry=geom, crop=CropRect(), masks=[],
        password_boxes_masked=0, frame_hash="a" * 64, elements=[elem], observation_ms=1.0, captured_at=time.time(),
    )
    # Click 10px ABOVE the element border (y = 90/420 = 0.214 -> client_y=90, outside 100..152 but within 18px pad!)
    prop = ActionProposal(
        action=ActionType.CLICK, target="Practice field", x=0.5, y=90.0 / 420.0, element_id=1,
        expected_change="Focus field", reason="Near-miss rounding test",
    )
    tok = reg.issue(run_id="snap1", step_index=1, geometry=geom, frame_hash=frame.frame_hash, proposal=prop)
    res = ex.execute_step(run_id="snap1", frame=frame, proposal=prop, mode=ExecutionMode.DRIVE, token=tok)
    assert res.ok is True
    # Should snap cleanly to exact center (100+320=420, 80+126=206)!
    assert res.target_screen_pos == (420, 206)


def test_human_full_mainwindow_journey(tmp_path):
    """Simulate a human opening Skydive Pro, switching tabs, applying presets, rejecting, approving & exporting."""
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(DARK_STYLESHEET)

    ad = FakeDesktopAdapter()
    win = MainWindow(
        adapter=ad,
        settings=AppSettings(
            provider="demo",
            require_outgoing_consent=False,
            allow_drive_mode=True,
            companion_enabled=False,
            tray_enabled=False,
            global_hotkeys_enabled=False,
            show_tutorial_on_startup=False,
        ),
        credentials=CredentialStore(),
        artifacts=ArtifactStore(base_dir=tmp_path / "runs"),
        notes=AppNotesStore(path=tmp_path / "notes.json"),
    )
    win._workflows = WorkflowStore(path=tmp_path / "workflows.json")
    win._controller.verifier.set_deterministic_reader(lambda: ad.field_text)
    win.show()
    app.processEvents()

    # Human visits all 4 tabs
    for tab_i in (1, 2, 3, 0):
        win._tabs.setCurrentIndex(tab_i)
        app.processEvents()

    # Human clicks "Practice Demo" workflow preset
    demo_wf = [w for w in win._workflows.list_all() if w.name == "Practice Demo"][0]
    win._apply_workflow(demo_wf)
    assert win._mode == ExecutionMode.BACKGROUND
    assert "Hello, Founder Labs" in win._task_input.text()

    # Human saves a custom workflow
    win._save_current_as_workflow()
    assert any(not w.builtin for w in win._workflows.list_all())

    # Human runs task and REJECTS Step 1 via approval card -> zero mutation!
    win._start_run()
    deadline = time.time() + 5.0
    while time.time() < deadline and not win._approval_card.isVisible():
        app.processEvents()
        time.sleep(0.01)
    assert win._approval_card.isVisible() is True
    assert "LOW RISK" in win._approval_risk_badge.text()
    win._answer_approval("rejected")
    win._controller.wait_until_done(timeout=5.0)
    app.processEvents()
    assert ad.field_text == ""
    assert ad._saved_count == 0

    # Human runs again and APPROVES every step -> verified Done + Save untouched!
    win._start_run()
    deadline = time.time() + 8.0
    while time.time() < deadline and win._controller.is_running:
        app.processEvents()
        if win._approval_card.isVisible():
            win._answer_approval("approved")
        time.sleep(0.01)
    win._controller.wait_until_done(timeout=5.0)
    app.processEvents()
    assert ad.field_text == "Hello, Founder Labs"
    assert ad._saved_count == 0

    # Human checks Artifacts & JSON export scrubbing
    runs = win._artifacts.list_runs()
    assert len(runs) == 2
    exported = json.loads(win._artifacts.render_export_json(runs[0]))
    assert "Hello, Founder Labs" not in json.dumps(exported["steps"])
    assert "[typed 19 chars: text]" in json.dumps(exported["steps"])

    win.close()
