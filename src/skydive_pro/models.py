"""Strict Pydantic v2 data contracts for Skydive Pro.

Every model response passes through ``ActionProposal`` with
``extra="forbid"`` so unknown fields, out-of-range coordinates, multiple
actions, shell commands, and unbounded inputs are rejected before execution.
"""

from __future__ import annotations

import hashlib
import time
import uuid
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .config import (
    MAX_EXPECTED_CHANGE_CHARS,
    MAX_REASON_CHARS,
    MAX_SCROLL_DELTA,
    MAX_TARGET_CHARS,
    MAX_TYPED_TEXT_CHARS,
    MIN_SCROLL_DELTA,
)


class ExecutionMode(str, Enum):
    """Operating modes inspired by Freefall + Founder Labs safety defaults."""

    DRY_RUN = "dry-run"
    GUIDE = "guide"
    BACKGROUND = "background"
    DRIVE = "drive"


class CompanionState(str, Enum):
    """Visual state of the floating on-screen companion indicator."""

    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    WORKING = "working"
    PAUSED = "paused"
    ERROR = "error"
    DONE = "done"


class ActionType(str, Enum):
    """Validated single-step actions (rich desktop grammar + Guide annotations)."""

    CLICK = "click"
    DOUBLE_CLICK = "double_click"
    RIGHT_CLICK = "right_click"
    DRAG = "drag"
    TYPE_TEXT = "type_text"
    PRESS_KEY = "press_key"
    SCROLL = "scroll"
    OPEN_TARGET = "open_target"
    WAIT = "wait"
    DONE = "done"
    ASK_USER = "ask_user"


class GuideAnnotationKind(str, Enum):
    """Non-acting visual annotations allowed in Guide mode."""

    POINT = "point"
    CIRCLE = "circle"
    HIGHLIGHT = "highlight"
    ARROW = "arrow"


class MaskRect(BaseModel):
    """Normalized [0, 1] opaque redaction rectangle on a captured frame."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    x1: float = Field(ge=0.0, le=1.0)
    y1: float = Field(ge=0.0, le=1.0)
    x2: float = Field(ge=0.0, le=1.0)
    y2: float = Field(ge=0.0, le=1.0)
    source: str = "user"

    @model_validator(mode="after")
    def _ensure_ordered(self) -> "MaskRect":
        if self.x2 <= self.x1 or self.y2 <= self.y1:
            raise ValueError("Mask rectangle must have positive width and height")
        return self


class CropRect(BaseModel):
    """Normalized [0, 1] crop region relative to the raw client-area capture."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    x1: float = Field(default=0.0, ge=0.0, le=1.0)
    y1: float = Field(default=0.0, ge=0.0, le=1.0)
    x2: float = Field(default=1.0, ge=0.0, le=1.0)
    y2: float = Field(default=1.0, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _ensure_ordered(self) -> "CropRect":
        if self.x2 <= self.x1 or self.y2 <= self.y1:
            raise ValueError("Crop rectangle must have positive width and height")
        return self


class ActionProposal(BaseModel):
    """Strict single-step response contract enforced on EVERY model reply.

    Rules (Founder Labs #14):
    - Required: ``action``, ``target``, ``expected_change``, ``reason``.
    - Only allowed actions: click, type_text, scroll, wait, done, ask_user.
    - ``x`` and ``y`` required in [0, 1] for ``click``; forbidden otherwise.
    - ``text`` required and bounded for ``type_text``; forbidden otherwise.
    - ``delta`` required small signed int for ``scroll``; forbidden otherwise.
    - ``element_id`` optional UIA element reference (#N) for deterministic targeting.
    - Rejects unknown fields, multiple actions, shell commands, and empty reasons.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    action: ActionType
    target: str = Field(min_length=1, max_length=MAX_TARGET_CHARS)
    expected_change: str = Field(min_length=1, max_length=MAX_EXPECTED_CHANGE_CHARS)
    reason: str = Field(min_length=1, max_length=MAX_REASON_CHARS)

    x: float | None = Field(default=None, ge=0.0, le=1.0)
    y: float | None = Field(default=None, ge=0.0, le=1.0)
    x2: float | None = Field(default=None, ge=0.0, le=1.0)
    y2: float | None = Field(default=None, ge=0.0, le=1.0)
    text: str | None = Field(default=None, max_length=MAX_TYPED_TEXT_CHARS)
    key_chord: str | None = Field(default=None, max_length=48)
    open_uri: str | None = Field(default=None, max_length=200)
    delta: int | None = Field(default=None, ge=MIN_SCROLL_DELTA, le=MAX_SCROLL_DELTA)
    element_id: int | None = Field(default=None, ge=1, le=9999)
    wait_ms: int | None = Field(default=None, ge=100, le=5000)

    @field_validator("target", "expected_change", "reason")
    @classmethod
    def _reject_control_chars(cls, v: str) -> str:
        if any(ord(ch) < 32 and ch not in ("\t", " ") for ch in v):
            raise ValueError("Control characters are not allowed in text metadata")
        return v

    @model_validator(mode="after")
    def _validate_action_fields(self) -> "ActionProposal":
        a = self.action
        if a in (ActionType.CLICK, ActionType.DOUBLE_CLICK, ActionType.RIGHT_CLICK):
            if self.x is None or self.y is None:
                raise ValueError(f"{a.value} action requires normalized x and y in [0, 1]")
            if any(v is not None for v in (self.x2, self.y2, self.text, self.key_chord, self.open_uri, self.delta, self.wait_ms)):
                raise ValueError(f"{a.value} action cannot include extra input parameters")
        elif a == ActionType.DRAG:
            if any(v is None for v in (self.x, self.y, self.x2, self.y2)):
                raise ValueError("drag action requires normalized x, y, x2, y2 in [0, 1]")
            if any(v is not None for v in (self.text, self.key_chord, self.open_uri, self.delta, self.wait_ms)):
                raise ValueError("drag action cannot include text, key_chord, open_uri, delta, or wait_ms")
        elif a == ActionType.TYPE_TEXT:
            if self.text is None or len(self.text) == 0:
                raise ValueError("type_text action requires non-empty bounded text")
            if any(v is not None for v in (self.x, self.y, self.x2, self.y2, self.key_chord, self.open_uri, self.delta, self.wait_ms)):
                raise ValueError("type_text action cannot include extra input parameters")
        elif a == ActionType.PRESS_KEY:
            if not self.key_chord or not self.key_chord.strip():
                raise ValueError("press_key action requires a non-empty key_chord")
            if any(v is not None for v in (self.x, self.y, self.x2, self.y2, self.text, self.open_uri, self.delta, self.wait_ms)):
                raise ValueError("press_key action cannot include extra input parameters")
        elif a == ActionType.OPEN_TARGET:
            if not self.open_uri or not self.open_uri.strip():
                raise ValueError("open_target action requires a non-empty open_uri")
            if any(v is not None for v in (self.x, self.y, self.x2, self.y2, self.text, self.key_chord, self.delta, self.wait_ms)):
                raise ValueError("open_target action cannot include extra input parameters")
        elif a == ActionType.SCROLL:
            if self.delta is None or self.delta == 0:
                raise ValueError("scroll action requires a non-zero signed delta")
            if any(v is not None for v in (self.x2, self.y2, self.text, self.key_chord, self.open_uri, self.wait_ms)):
                raise ValueError("scroll action cannot include extra input parameters")
        elif a == ActionType.WAIT:
            if any(v is not None for v in (self.x, self.y, self.x2, self.y2, self.text, self.key_chord, self.open_uri, self.delta)):
                raise ValueError("wait action cannot include input parameters")
        elif a in (ActionType.DONE, ActionType.ASK_USER):
            if any(v is not None for v in (self.x, self.y, self.x2, self.y2, self.text, self.key_chord, self.open_uri, self.delta, self.wait_ms)):
                raise ValueError(f"{a.value} action cannot include input parameters")
        return self

    def canonical_digest(self) -> str:
        """Return deterministic SHA-256 hex digest of this exact action."""
        payload = self.model_dump_json(exclude_none=True)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class VerificationVerdict(str, Enum):
    PASSED = "passed"
    FAILED = "failed"
    UNCERTAIN = "uncertain"


class VerificationResult(BaseModel):
    """Structured result of deterministic or visual post-action verification."""

    model_config = ConfigDict(extra="forbid")

    verdict: VerificationVerdict
    method: Literal["deterministic", "visual", "simulated", "skipped"]
    evidence: str = Field(min_length=1, max_length=400)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class RiskDecision(str, Enum):
    ALLOW = "allow"
    REQUIRE_APPROVAL = "require_approval"
    BLOCK = "block"


class PolicyCheckResult(BaseModel):
    """Result from the local safety gate."""

    model_config = ConfigDict(extra="forbid")

    decision: RiskDecision
    category: str = "ordinary"
    reason: str
    requires_manual_handoff: bool = False
    requires_explicit_ack: bool = False


class UIElementInfo(BaseModel):
    """Sanitized accessibility/UIA control exposed as #N (never password values!)."""

    model_config = ConfigDict(extra="forbid")

    element_id: int = Field(ge=1)
    control_type: str
    name: str = ""
    automation_id: str = ""
    is_password: bool = False
    is_enabled: bool = True
    # Bounding box in window client pixels (x1, y1, x2, y2)
    left: int = 0
    top: int = 0
    right: int = 0
    bottom: int = 0

    def center_px(self) -> tuple[int, int]:
        return ((self.left + self.right) // 2, (self.top + self.bottom) // 2)

    def to_prompt_line(self) -> str:
        label = "[PASSWORD FIELD - BLOCKED]" if self.is_password else (self.name or self.automation_id or "(unnamed)")
        return f"#{self.element_id} {self.control_type} \"{label[:80]}\" bbox=({self.left},{self.top},{self.right},{self.bottom})"


class WindowGeometry(BaseModel):
    """Snapshot of the target window's screen & client geometry + identity."""

    model_config = ConfigDict(extra="forbid")

    hwnd: int
    title: str
    process_name: str
    pid: int
    client_left: int
    client_top: int
    client_width: int = Field(gt=0)
    client_height: int = Field(gt=0)
    dpi_scale: float = Field(default=1.0, gt=0.0)
    is_elevated: bool = False
    is_minimized: bool = False
    is_visible: bool = True
    is_password_manager: bool = False
    is_practice_window: bool = False
    captured_at: float = Field(default_factory=time.time)

    def matches_state(self, other: "WindowGeometry", tol_px: int = 4) -> tuple[bool, str]:
        """Verify window identity, size, and position have not drifted."""
        if self.hwnd != other.hwnd:
            return False, "Target window handle changed"
        if self.pid != other.pid:
            return False, "Target process identity (PID) changed"
        if self.process_name.lower() != other.process_name.lower():
            return False, "Target process executable changed"
        if abs(self.client_left - other.client_left) > tol_px or abs(self.client_top - other.client_top) > tol_px:
            return False, "Target window moved unexpectedly"
        if abs(self.client_width - other.client_width) > tol_px or abs(self.client_height - other.client_height) > tol_px:
            return False, "Target window resized unexpectedly"
        if abs(self.dpi_scale - other.dpi_scale) > 0.02:
            return False, "Display DPI scale changed unexpectedly"
        if other.is_elevated:
            return False, "Target window is elevated/UAC protected"
        if other.is_minimized or not other.is_visible:
            return False, "Target window is minimized or hidden"
        return True, "Geometry and identity verified"


class ApprovalToken(BaseModel):
    """Single-use approval token cryptographically bound to one exact action.

    Bound to: run_id, window_hwnd, frame_hash, action_digest, expiry_ts (rule #19).
    """

    model_config = ConfigDict(extra="forbid")

    token_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:16])
    run_id: str
    step_index: int = Field(ge=0)
    window_hwnd: int
    window_pid: int
    frame_hash: str = Field(min_length=16)
    action_digest: str = Field(min_length=16)
    issued_at: float = Field(default_factory=time.time)
    expires_at: float
    consumed: bool = False
    decision: Literal["approved", "rejected", "cancelled"] = "approved"


class ClockMetrics(BaseModel):
    """Freefall-inspired 6-clock step latency profiler (in milliseconds)."""

    model_config = ConfigDict(extra="forbid")

    observation_ms: float = 0.0
    transport_ms: float = 0.0
    inference_ms: float = 0.0
    dispatch_ms: float = 0.0
    app_response_ms: float = 0.0
    feedback_ms: float = 0.0

    @property
    def total_ms(self) -> float:
        return round(
            self.observation_ms
            + self.transport_ms
            + self.inference_ms
            + self.dispatch_ms
            + self.app_response_ms
            + self.feedback_ms,
            2,
        )


class PermissionStatus(BaseModel):
    """Single subsystem permission / readiness status row."""

    model_config = ConfigDict(extra="forbid")

    key: str
    title: str
    status: Literal["ready", "limited", "denied", "missing", "untested"]
    detail: str
    why_needed: str
    settings_target: str | None = None
    can_test: bool = True


class StepRecord(BaseModel):
    """Sanitized record of one step in a run (never stores keys or raw typed text)."""

    model_config = ConfigDict(extra="forbid")

    step_index: int
    timestamp: float = Field(default_factory=time.time)
    mode: ExecutionMode
    source: Literal["model", "instant", "demo", "live"] = "model"
    sanitized_action: str
    action_type: str
    target_label: str
    expected_change: str
    reason: str
    approval_decision: Literal[
        "approved",
        "rejected",
        "cancelled",
        "dry-run",
        "guide-only",
        "blocked",
        "auto-instant",
        "auto-safe",
    ]
    policy_category: str = "ordinary"
    verification: VerificationResult | None = None
    clocks: ClockMetrics = Field(default_factory=ClockMetrics)
    before_image_rel: str | None = None
    after_image_rel: str | None = None
    error: str | None = None


class RunRecord(BaseModel):
    """Complete sanitized history record for one run."""

    model_config = ConfigDict(extra="forbid")

    run_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    started_at: float = Field(default_factory=time.time)
    ended_at: float | None = None
    task: str
    provider: str
    model_id: str
    mode: ExecutionMode
    target_app_label: str  # Sanitized label (no private document titles!)
    destination_disclosure: str
    stop_reason: str = "running"
    images_saved: bool = False
    steps: list[StepRecord] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class GuideAnnotation(BaseModel):
    """Visual overlay instruction for Guide mode (never posts OS input)."""

    model_config = ConfigDict(extra="forbid")

    kind: GuideAnnotationKind
    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)
    x2: float | None = Field(default=None, ge=0.0, le=1.0)
    y2: float | None = Field(default=None, ge=0.0, le=1.0)
    radius: float = Field(default=0.04, ge=0.01, le=0.35)
    label: str = ""
