"""End-to-end offline tests: executor focus/geometry checks, Reject/Stop zero-input, caps, Demo flow."""

import threading
import time

from PIL import Image

from skydive_pro.artifacts import ArtifactStore
from skydive_pro.config import AppSettings
from skydive_pro.controller import RunController
from skydive_pro.credentials import CredentialStore
from skydive_pro.models import ActionProposal, ActionType, ExecutionMode, VerificationResult, VerificationVerdict
from skydive_pro.platform.fake_adapter import FakeDesktopAdapter
from skydive_pro.providers.base import PlannerProvider


def _make_controller(tmp_path, adapter=None, max_steps=10):
    ad = adapter or FakeDesktopAdapter()
    settings = AppSettings(provider="demo", max_steps=max_steps, require_outgoing_consent=False, allow_drive_mode=True)
    creds = CredentialStore()
    art = ArtifactStore(base_dir=tmp_path / "runs")
    ctrl = RunController(adapter=ad, settings=settings, credentials=creds, artifacts=art)
    ctrl.verifier.set_deterministic_reader(lambda: ad.field_text)
    ctrl.enable_emergency_stop()
    return ctrl, ad, art


def test_practice_end_to_end_demo_flow(tmp_path):
    ctrl, ad, art = _make_controller(tmp_path)
    hwnd = ad.list_windows()[0].hwnd
    ok, _ = ctrl.start_run(
        hwnd=hwnd,
        task="Click the blank practice field. Type Hello, Founder Labs exactly once. Verify the text and stop. Leave Save untouched.",
        mode=ExecutionMode.BACKGROUND,
        auto_approve_for_tests=True,
    )
    assert ok is True
    run = ctrl.wait_until_done(timeout=10.0)
    assert run is not None
    assert ad.field_text == "Hello, Founder Labs"
    assert ad._saved_count == 0
    assert "Done:" in run.stop_reason
    # Ensure raw typed text NEVER leaked into steps[] or stop_reason of saved artifact JSON!
    import json

    parsed = json.loads(art.render_export_json(run))
    steps_blob = json.dumps(parsed["steps"])
    assert "Hello, Founder Labs" not in steps_blob
    assert "Hello, Founder Labs" not in parsed["stop_reason"]
    assert "[typed 19 chars: text]" in steps_blob


def test_reject_produces_zero_input(tmp_path):
    ctrl, ad, _ = _make_controller(tmp_path)
    events = []
    ctrl.set_event_callback(lambda et, p: events.append((et, p)))
    hwnd = ad.list_windows()[0].hwnd

    def _reject_when_asked():
        for _ in range(100):
            if any(et == "approval_required" for et, _ in events):
                ctrl.resolve_approval("rejected")
                return
            time.sleep(0.01)

    t = threading.Thread(target=_reject_when_asked, daemon=True)
    t.start()
    ctrl.start_run(hwnd=hwnd, task="Click the blank practice field. Type Hello, Founder Labs.", mode=ExecutionMode.BACKGROUND)
    run = ctrl.wait_until_done(timeout=10.0)
    t.join(timeout=2.0)

    assert run is not None
    assert ad.field_text == ""
    assert not any(e["kind"] in ("click_bg", "click_screen", "type_bg", "type_text") for e in ad.events)
    assert "rejected" in run.stop_reason.lower()


def test_emergency_stop_discards_late_model_response(tmp_path):
    class SlowProvider(PlannerProvider):
        provider_id = "slow"

        def disclosure_text(self):
            return "local"

        def list_models(self):
            return ["slow"]

        def probe_synthetic(self, model):
            return True, "ok"

        def propose_next_step(self, **_kw):
            time.sleep(0.4)
            return ActionProposal(action=ActionType.CLICK, target="Field", x=0.5, y=0.3, expected_change="x", reason="x"), 400.0

        def verify_visual_change(self, **_kw):
            return VerificationResult(verdict=VerificationVerdict.PASSED, method="simulated", evidence="ok")

    ctrl, ad, _ = _make_controller(tmp_path)
    hwnd = ad.list_windows()[0].hwnd
    ctrl.start_run(
        hwnd=hwnd,
        task="Click field",
        mode=ExecutionMode.BACKGROUND,
        auto_approve_for_tests=True,
        skip_consent_for_local_or_tests=True,
        provider_override=SlowProvider(),
    )
    time.sleep(0.1)
    ctrl.emergency_stop("Esc x2 pressed")
    run = ctrl.wait_until_done(timeout=5.0)
    assert run is not None
    assert not any(e["kind"] in ("click_bg", "click_screen", "type_bg", "type_text") for e in ad.events)


def test_focus_and_geometry_change_invalidates_execution(tmp_path):
    ctrl, ad, _ = _make_controller(tmp_path)
    events = []
    ctrl.set_event_callback(lambda et, p: events.append((et, p)))
    hwnd = ad.list_windows()[0].hwnd

    def _move_then_approve():
        for _ in range(100):
            if any(et == "approval_required" for et, _ in events):
                ad.set_geometry(left=500, top=400)  # window jumped!
                ctrl.resolve_approval("approved")
                return
            time.sleep(0.01)

    t = threading.Thread(target=_move_then_approve, daemon=True)
    t.start()
    ctrl.start_run(hwnd=hwnd, task="Click practice field", mode=ExecutionMode.BACKGROUND)
    run = ctrl.wait_until_done(timeout=10.0)
    t.join(timeout=2.0)

    assert run is not None
    assert "moved" in run.stop_reason.lower()
    assert not any(e["kind"] in ("click_bg", "click_screen") for e in ad.events)


def test_revoked_permissions_blocks_capture(tmp_path):
    ad = FakeDesktopAdapter()
    ad._permission_capture_ok = False
    ctrl, _, _ = _make_controller(tmp_path, adapter=ad)
    errors = []
    ctrl.set_event_callback(lambda et, p: errors.append(p) if et == "error" else None)
    ctrl.start_run(hwnd=ad.list_windows()[0].hwnd, task="Test", mode=ExecutionMode.DRY_RUN)
    ctrl.wait_until_done(timeout=5.0)
    assert any("denied" in e.lower() for e in errors)


def test_never_repeats_uncertain_click(tmp_path):
    calls = {"n": 0}

    class NoOpClickProvider(PlannerProvider):
        provider_id = "noop"

        def disclosure_text(self):
            return "local"

        def list_models(self):
            return ["noop"]

        def probe_synthetic(self, model):
            return True, "ok"

        def propose_next_step(self, **_kw):
            calls["n"] += 1
            # Click dead empty space so screen does not change
            return ActionProposal(action=ActionType.CLICK, target="Empty corner", x=0.05, y=0.95, expected_change="Menu opens", reason="Try click"), 1.0

        def verify_visual_change(self, **_kw):
            return VerificationResult(verdict=VerificationVerdict.UNCERTAIN, method="visual", evidence="Unchanged")

    ctrl, ad, _ = _make_controller(tmp_path)
    ctrl.start_run(
        hwnd=ad.list_windows()[0].hwnd,
        task="Click empty area",
        mode=ExecutionMode.BACKGROUND,
        auto_approve_for_tests=True,
        skip_consent_for_local_or_tests=True,
        provider_override=NoOpClickProvider(),
    )
    run = ctrl.wait_until_done(timeout=10.0)
    assert calls["n"] == 1
    assert run is not None and "uncertain" in run.stop_reason.lower()
