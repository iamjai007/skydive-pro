"""Tests for safety policy blocks and single-use action-bound approval tokens."""

import time

import pytest

from skydive_pro.models import ActionProposal, ActionType, ExecutionMode, RiskDecision, WindowGeometry
from skydive_pro.policy import ApprovalRegistry, SafetyPolicy


def _geom(hwnd=100, pid=200, proc="notepad.exe", elevated=False, pm=False):
    return WindowGeometry(
        hwnd=hwnd,
        title="Safe Window",
        process_name=proc,
        pid=pid,
        client_left=10,
        client_top=20,
        client_width=640,
        client_height=480,
        is_elevated=elevated,
        is_password_manager=pm,
    )


@pytest.mark.parametrize(
    "target,reason",
    [
        ("Password box", "Enter login password"),
        ("Pay Now button", "Complete credit card checkout"),
        ("Send Email button", "Confirm send message"),
        ("Delete Forever", "Empty recycle bin"),
        ("PowerShell window", "Open terminal shell"),
        ("UAC dialog", "Grant permission dialog"),
    ],
)
def test_blocks_sensitive_action_categories(target, reason):
    pol = SafetyPolicy()
    p = ActionProposal(action=ActionType.CLICK, target=target, x=0.5, y=0.5, expected_change="x", reason=reason)
    res = pol.evaluate_proposal(p, _geom(), ExecutionMode.BACKGROUND)
    assert res.decision == RiskDecision.BLOCK
    assert res.requires_manual_handoff is True


def test_blocks_elevated_and_password_manager_windows():
    pol = SafetyPolicy()
    p = ActionProposal(action=ActionType.CLICK, target="Button", x=0.5, y=0.5, expected_change="x", reason="Click")
    assert pol.evaluate_proposal(p, _geom(elevated=True), ExecutionMode.BACKGROUND).decision == RiskDecision.BLOCK
    assert pol.evaluate_proposal(p, _geom(pm=True), ExecutionMode.BACKGROUND).decision == RiskDecision.BLOCK


def test_blocks_destructive_hotkeys():
    pol = SafetyPolicy()
    for chord in ("alt+f4", "ctrl+w", "ctrl+q", "win+r", "ctrl+shift+esc"):
        assert pol.evaluate_hotkey(chord).decision == RiskDecision.BLOCK


def test_drive_mode_requires_explicit_opt_in():
    pol = SafetyPolicy()
    p = ActionProposal(action=ActionType.CLICK, target="Practice field", x=0.5, y=0.3, expected_change="x", reason="Focus")
    assert pol.evaluate_proposal(p, _geom(), ExecutionMode.DRIVE, allow_drive_mode=False).decision == RiskDecision.BLOCK
    assert (
        pol.evaluate_proposal(p, _geom(), ExecutionMode.DRIVE, allow_drive_mode=True).decision
        == RiskDecision.REQUIRE_APPROVAL
    )


def test_single_use_approval_token_binding_and_invalidation():
    reg = ApprovalRegistry()
    g = _geom()
    p = ActionProposal(action=ActionType.CLICK, target="Field", x=0.4, y=0.3, expected_change="Focus", reason="Focus")
    tok = reg.issue(run_id="r1", step_index=1, geometry=g, frame_hash="a" * 64, proposal=p, ttl_seconds=30.0)

    # Wrong frame hash -> rejected
    ok, msg = reg.validate_and_consume(tok, run_id="r1", geometry=g, frame_hash="b" * 64, proposal=p)
    assert ok is False and "frame" in msg.lower()

    # Wrong window -> rejected
    ok, _ = reg.validate_and_consume(tok, run_id="r1", geometry=_geom(hwnd=999), frame_hash="a" * 64, proposal=p)
    assert ok is False

    # Wrong action -> rejected
    p2 = ActionProposal(action=ActionType.CLICK, target="Save", x=0.2, y=0.8, expected_change="Save", reason="Save")
    ok, _ = reg.validate_and_consume(tok, run_id="r1", geometry=g, frame_hash="a" * 64, proposal=p2)
    assert ok is False

    # Expired token -> rejected
    tok_exp = reg.issue(run_id="r1", step_index=2, geometry=g, frame_hash="a" * 64, proposal=p, ttl_seconds=5.0)
    ok, msg = reg.validate_and_consume(
        tok_exp, run_id="r1", geometry=g, frame_hash="a" * 64, proposal=p, now=time.time() + 100.0
    )
    assert ok is False and "expired" in msg.lower()

    # Valid exact consumption succeeds ONCE, second attempt fails!
    ok, _ = reg.validate_and_consume(tok, run_id="r1", geometry=g, frame_hash="a" * 64, proposal=p)
    assert ok is True
    ok2, msg2 = reg.validate_and_consume(tok, run_id="r1", geometry=g, frame_hash="a" * 64, proposal=p)
    assert ok2 is False and "already used" in msg2.lower()
