"""Tests for rich action grammar (double_click, right_click, drag, press_key, open_target) and Power User profile."""

import time

import pytest

from skydive_pro.capture import CapturedFrame
from skydive_pro.executor import StepExecutor
from skydive_pro.models import (
    ActionProposal,
    ActionType,
    CropRect,
    ExecutionMode,
    RiskDecision,
    WindowGeometry,
)
from skydive_pro.platform.fake_adapter import FakeDesktopAdapter
from skydive_pro.policy import ApprovalRegistry, SafetyPolicy
from skydive_pro.providers.base import ProviderCallError, parse_strict_action_json


def _geom(proc="chrome.exe", elevated=False, pm=False):
    return WindowGeometry(
        hwnd=501,
        title="Browser",
        process_name=proc,
        pid=99,
        client_left=0,
        client_top=0,
        client_width=800,
        client_height=600,
        is_elevated=elevated,
        is_password_manager=pm,
    )


def test_rich_action_schemas_validate_and_reject_bad_combos():
    p_dc = parse_strict_action_json(
        '{"action":"double_click","target":"Item","x":0.4,"y":0.5,"expected_change":"Opens","reason":"Open item"}'
    )
    assert p_dc.action == ActionType.DOUBLE_CLICK

    p_rc = parse_strict_action_json(
        '{"action":"right_click","target":"Item","x":0.4,"y":0.5,"expected_change":"Menu","reason":"Context menu"}'
    )
    assert p_rc.action == ActionType.RIGHT_CLICK

    p_drag = parse_strict_action_json(
        '{"action":"drag","target":"Slider","x":0.2,"y":0.5,"x2":0.8,"y2":0.5,"expected_change":"Moved","reason":"Slide"}'
    )
    assert p_drag.action == ActionType.DRAG and p_drag.x2 == 0.8

    p_pk = parse_strict_action_json(
        '{"action":"press_key","target":"Search","key_chord":"enter","expected_change":"Submits","reason":"Submit query"}'
    )
    assert p_pk.key_chord == "enter"

    p_op = parse_strict_action_json(
        '{"action":"open_target","target":"Site","open_uri":"https://youtube.com","expected_change":"Opens","reason":"Go to site"}'
    )
    assert p_op.open_uri == "https://youtube.com"

    # Drag missing x2/y2 must fail
    with pytest.raises(ProviderCallError):
        parse_strict_action_json(
            '{"action":"drag","target":"Slider","x":0.2,"y":0.5,"expected_change":"Moved","reason":"Slide"}'
        )


def test_strict_blocks_vs_power_user_explicit_ack():
    pol = SafetyPolicy()
    p_del = ActionProposal(
        action=ActionType.CLICK,
        target="Delete repository",
        x=0.5,
        y=0.8,
        expected_change="Repository deleted",
        reason="Delete selected repo",
    )

    # Strict (default) hard-blocks
    strict_res = pol.evaluate_proposal(p_del, _geom(), ExecutionMode.DRIVE, allow_drive_mode=True, power_user_confirm=False)
    assert strict_res.decision == RiskDecision.BLOCK

    # Power User unlocks WITH mandatory explicit high-risk acknowledgment checkbox
    pu_res = pol.evaluate_proposal(p_del, _geom(), ExecutionMode.DRIVE, allow_drive_mode=True, power_user_confirm=True)
    assert pu_res.decision == RiskDecision.REQUIRE_APPROVAL
    assert pu_res.requires_explicit_ack is True
    assert pu_res.category == "deletion"

    # Power User unlocks shell window WITH explicit ack
    win_pu = pol.evaluate_window(_geom(proc="powershell.exe"), power_user_confirm=True)
    assert win_pu.decision == RiskDecision.REQUIRE_APPROVAL and win_pu.requires_explicit_ack is True

    # Power User unlocks destructive hotkey WITH explicit ack
    hk_pu = pol.evaluate_hotkey("ctrl+w", power_user_confirm=True)
    assert hk_pu.decision == RiskDecision.REQUIRE_APPROVAL and hk_pu.requires_explicit_ack is True

    # OS integrity boundary (elevated / UAC) remains protected even in Power User mode
    assert pol.evaluate_window(_geom(elevated=True), power_user_confirm=True).decision == RiskDecision.BLOCK


def test_executor_runs_double_click_right_click_drag_press_key_open_target():
    ad = FakeDesktopAdapter()
    reg = ApprovalRegistry()
    ex = StepExecutor(ad, reg)
    geom = ad.list_windows()[0]
    img, _, _ = ad.capture_client_area(geom.hwnd)
    frame = CapturedFrame(
        raw_image=img, outgoing_image=img, geometry=geom, crop=CropRect(), masks=[],
        password_boxes_masked=0, frame_hash="c" * 64, elements=[], observation_ms=1.0, captured_at=time.time(),
    )

    cases = [
        ActionProposal(action=ActionType.DOUBLE_CLICK, target="Box", x=0.5, y=0.3, expected_change="x", reason="dc"),
        ActionProposal(action=ActionType.RIGHT_CLICK, target="Box", x=0.5, y=0.3, expected_change="x", reason="rc"),
        ActionProposal(action=ActionType.DRAG, target="Slider", x=0.2, y=0.5, x2=0.8, y2=0.5, expected_change="x", reason="dr"),
        ActionProposal(action=ActionType.PRESS_KEY, target="Input", key_chord="enter", expected_change="x", reason="pk"),
        ActionProposal(action=ActionType.OPEN_TARGET, target="App", open_uri="notepad", expected_change="x", reason="op"),
    ]
    for idx, prop in enumerate(cases, start=1):
        tok = reg.issue(run_id="rich1", step_index=idx, geometry=geom, frame_hash=frame.frame_hash, proposal=prop)
        res = ex.execute_step(run_id="rich1", frame=frame, proposal=prop, mode=ExecutionMode.DRIVE, token=tok)
        assert res.ok is True, f"{prop.action} failed: {res.message}"

    kinds = [e["kind"] for e in ad.events]
    assert "drag_screen" in kinds
    assert "hotkey" in kinds
    assert "open_target" in kinds


def test_hands_free_auto_approves_only_ordinary_steps(tmp_path):
    from skydive_pro.artifacts import ArtifactStore
    from skydive_pro.config import AppSettings
    from skydive_pro.controller import RunController
    from skydive_pro.credentials import CredentialStore
    from skydive_pro.providers.base import PlannerProvider

    class ScriptedProvider(PlannerProvider):
        provider_id = "demo"

        def __init__(self, proposals):
            self._items = list(proposals)

        def disclosure_text(self):
            return "local test"

        def list_models(self):
            return ["test"]

        def probe_synthetic(self, model):
            return True, "ok"

        def propose_next_step(self, **_kw):
            return self._items.pop(0), 1.0

        def verify_visual_change(self, **_kw):
            raise AssertionError("not used")

    # 1) Ordinary click auto-executes with decision="auto-safe" (zero manual click!)
    ad = FakeDesktopAdapter()
    hwnd = ad.list_windows()[0].hwnd
    ctrl = RunController(
        adapter=ad,
        settings=AppSettings(
            provider="demo",
            auto_approve_safe_steps=True,
            require_outgoing_consent=False,
            allow_drive_mode=True,
            safety_profile="power_user",
        ),
        credentials=CredentialStore(),
        artifacts=ArtifactStore(base_dir=tmp_path / "runs1"),
    )
    ok, _ = ctrl.start_run(
        hwnd=hwnd,
        task="Click box then finish",
        mode=ExecutionMode.BACKGROUND,
        provider_override=ScriptedProvider(
            [
                ActionProposal(action=ActionType.CLICK, target="Practice field", x=0.5, y=0.3, expected_change="Focus", reason="Ordinary click"),
                ActionProposal(action=ActionType.DONE, target="Done", expected_change="Complete", reason="All set"),
            ]
        ),
    )
    assert ok is True
    rec = ctrl.wait_until_done(timeout=5.0)
    assert rec is not None
    assert rec.steps[0].approval_decision == "auto-safe"

    # 2) High-risk deletion step MUST STILL pause for explicit human approval even with Hands-Free ON!
    approval_prompts = []

    def _on_evt(et, payload):
        if et == "approval_required":
            approval_prompts.append(payload)
            ctrl2.resolve_approval("rejected")

    ad2 = FakeDesktopAdapter()
    ctrl2 = RunController(
        adapter=ad2,
        settings=AppSettings(
            provider="demo",
            auto_approve_safe_steps=True,
            require_outgoing_consent=False,
            allow_drive_mode=True,
            safety_profile="power_user",
        ),
        credentials=CredentialStore(),
        artifacts=ArtifactStore(base_dir=tmp_path / "runs2"),
        on_event=_on_evt,
    )
    ok2, _ = ctrl2.start_run(
        hwnd=ad2.list_windows()[0].hwnd,
        task="Delete old repo",
        mode=ExecutionMode.BACKGROUND,
        provider_override=ScriptedProvider(
            [
                ActionProposal(action=ActionType.CLICK, target="Delete repository", x=0.5, y=0.8, expected_change="Deleted", reason="Remove repo"),
            ]
        ),
    )
    assert ok2 is True
    rec2 = ctrl2.wait_until_done(timeout=5.0)
    assert len(approval_prompts) == 1
    assert approval_prompts[0].requires_explicit_ack is True
    assert rec2 is not None and rec2.steps[0].approval_decision == "rejected"
