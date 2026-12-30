"""Core off-UI-thread run controller orchestrating Observe -> Plan -> Approve -> Act -> Verify.

Safety invariants:
- Model calls ALWAYS run on a background worker thread (UI never freezes!).
- Every run gets a monotonic ``_generation_id``; pressing Stop/Emergency Stop increments it,
  cancels pending waits, releases held inputs, revokes unused approval tokens, and discards
  any late model response cleanly.
- Reject/Cancel produces zero further OS input.
- Hard caps: max 10 steps, max 2 unchanged frames, max 2 minutes (configurable).
- Never repeats an uncertain click automatically.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

from .app_notes import AppNotesStore
from .artifacts import ArtifactStore
from .capture import CapturedFrame, CaptureService, image_change_ratio
from .config import AppSettings
from .credentials import CredentialStore
from .executor import StepExecutor
from .instant import InstantCommandMatcher
from .models import (
    ActionProposal,
    ActionType,
    ApprovalToken,
    ClockMetrics,
    CompanionState,
    CropRect,
    ExecutionMode,
    GuideAnnotation,
    MaskRect,
    RiskDecision,
    RunRecord,
    StepRecord,
    VerificationVerdict,
)
from .platform.base import DesktopAdapter
from .policy import ApprovalRegistry, SafetyPolicy
from .privacy import redact_secrets, sanitize_action_summary, sanitize_window_label
from .providers import PlannerProvider, ProviderCallError, build_provider
from .verifier import StepVerifier


@dataclass
class PendingApproval:
    run_id: str
    step_index: int
    frame: CapturedFrame
    proposal: ActionProposal
    token: ApprovalToken
    policy_reason: str
    destination_disclosure: str
    task: str
    event: threading.Event
    decision: str = "cancelled"  # "approved" | "rejected" | "cancelled"
    policy_category: str = "ordinary"
    requires_explicit_ack: bool = False


@dataclass
class PendingConsent:
    frame: CapturedFrame
    task: str
    destination: str
    event: threading.Event
    allowed: bool = False


class RunController:
    """Thread-safe orchestrator shared by the Qt UI, CLI, and MCP server."""

    def __init__(
        self,
        *,
        adapter: DesktopAdapter,
        settings: AppSettings,
        credentials: CredentialStore,
        artifacts: ArtifactStore,
        notes: AppNotesStore | None = None,
        on_event: Callable[[str, Any], None] | None = None,
    ) -> None:
        self.adapter = adapter
        self.settings = settings
        self.credentials = credentials
        self.artifacts = artifacts
        self.notes = notes or AppNotesStore()
        self.capture_svc = CaptureService(adapter)
        self.policy = SafetyPolicy()
        self.approvals = ApprovalRegistry()
        self.executor = StepExecutor(adapter, self.approvals)
        self.verifier = StepVerifier()
        self.instant = InstantCommandMatcher()
        self._emit_cb = on_event

        self._lock = threading.Lock()
        self._generation = 0
        self._pause_event = threading.Event()
        self._pause_event.set()  # set = not paused
        self._running = False
        self._worker: threading.Thread | None = None
        self._active_run: RunRecord | None = None
        self._pending_approval: PendingApproval | None = None
        self._pending_consent: PendingConsent | None = None
        self._stop_monitor_ready = False
        self._emergency_reason: str | None = None

    def set_event_callback(self, cb: Callable[[str, Any], None] | None) -> None:
        self._emit_cb = cb

    def _emit(self, event_type: str, payload: Any = None) -> None:
        if self._emit_cb:
            try:
                self._emit_cb(event_type, payload)
            except Exception:
                pass

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def stop_monitor_ready(self) -> bool:
        return self._stop_monitor_ready

    @property
    def active_run(self) -> RunRecord | None:
        return self._active_run

    def enable_emergency_stop(self) -> tuple[bool, str]:
        tol = 120 if self.settings.assistive_pointer_mode else self.settings.pointer_takeover_px
        ok, msg = self.adapter.start_emergency_monitor(
            on_emergency_stop=lambda reason: self.emergency_stop(reason),
            on_user_takeover=lambda reason: self._on_user_takeover(reason),
            pointer_tolerance_px=tol,
        )
        self._stop_monitor_ready = ok
        return ok, msg

    def disable_emergency_stop(self) -> None:
        self.adapter.stop_emergency_monitor()
        self._stop_monitor_ready = False

    def _on_user_takeover(self, reason: str) -> None:
        if self._running and self._active_run and self._active_run.mode == ExecutionMode.DRIVE:
            self.emergency_stop(reason)

    def pause(self) -> None:
        self._pause_event.clear()
        self._emit("companion", (CompanionState.PAUSED, "Paused"))
        self._emit("status", "Paused")

    def resume(self) -> None:
        self._pause_event.set()
        self._emit("companion", (CompanionState.WORKING, "Resumed"))
        self._emit("status", "Resumed")

    def emergency_stop(self, reason: str = "Stopped by user") -> None:
        """Immediately halt pending work, release held inputs, and discard late responses."""
        with self._lock:
            self._generation += 1
            self._emergency_reason = reason
            pa = self._pending_approval
            pc = self._pending_consent
            run = self._active_run
            if run:
                self.approvals.revoke_all_for_run(run.run_id)
        self.adapter.release_all_inputs()
        self.adapter.stop_speaking()
        self._pause_event.set()
        if pa:
            pa.decision = "cancelled"
            pa.event.set()
        if pc:
            pc.allowed = False
            pc.event.set()
        self._emit("companion", (CompanionState.PAUSED, reason))
        self._emit("status", reason)

    def resolve_approval(self, decision: str) -> None:
        with self._lock:
            pa = self._pending_approval
        if pa:
            pa.decision = decision if decision in ("approved", "rejected", "cancelled") else "cancelled"
            pa.event.set()

    def resolve_consent(self, allowed: bool) -> None:
        with self._lock:
            pc = self._pending_consent
        if pc:
            pc.allowed = bool(allowed)
            pc.event.set()

    def _is_cancelled(self, my_gen: int) -> bool:
        with self._lock:
            return my_gen != self._generation

    def start_run(
        self,
        *,
        hwnd: int,
        task: str,
        mode: ExecutionMode,
        crop: CropRect | None = None,
        masks: list[MaskRect] | None = None,
        auto_approve_for_tests: bool = False,
        skip_consent_for_local_or_tests: bool = False,
        provider_override: PlannerProvider | None = None,
        override_provider_id: str | None = None,
        model_override: str | None = None,
    ) -> tuple[bool, str]:
        clean_task = (task or "").strip()
        if not clean_task:
            return False, "Please enter a task first."
        if self._running:
            return False, "A run is already active. Stop it before starting a new one."

        # Refuse acting modes if emergency stop failed (Founder Labs #20)
        if mode in (ExecutionMode.BACKGROUND, ExecutionMode.DRIVE) and not self._stop_monitor_ready:
            ok_em, msg_em = self.enable_emergency_stop()
            if not ok_em:
                return False, f"Input disabled because emergency stop failed to start: {msg_em}"

        if mode == ExecutionMode.DRIVE and not self.settings.allow_drive_mode:
            return False, "Drive mode is locked. Enable 'Allow Drive mode' in Settings first."

        with self._lock:
            self._generation += 1
            my_gen = self._generation
            self._emergency_reason = None
            self._running = True
            self._pause_event.set()

        self._worker = threading.Thread(
            target=self._run_loop,
            name="skydive-run-worker",
            kwargs=dict(
                my_gen=my_gen,
                hwnd=hwnd,
                task=clean_task,
                mode=mode,
                crop=crop or CropRect(),
                masks=list(masks or ()),
                auto_approve=auto_approve_for_tests,
                skip_consent=skip_consent_for_local_or_tests,
                provider_override=provider_override,
                override_provider_id=override_provider_id,
                model_override=model_override,
            ),
            daemon=True,
        )
        self._worker.start()
        return True, "Run started"

    def wait_until_done(self, timeout: float = 15.0) -> RunRecord | None:
        if self._worker:
            self._worker.join(timeout=timeout)
        return self._active_run

    def _run_loop(
        self,
        *,
        my_gen: int,
        hwnd: int,
        task: str,
        mode: ExecutionMode,
        crop: CropRect,
        masks: list[MaskRect],
        auto_approve: bool,
        skip_consent: bool,
        provider_override: PlannerProvider | None,
        override_provider_id: str | None,
        model_override: str | None,
    ) -> None:
        run: RunRecord | None = None
        secrets = self.credentials.all_known_secrets()
        try:
            # Build strictly selected provider (zero silent switching)
            provider = provider_override or build_provider(self.settings, self.credentials, override_provider_id)
            model_id = model_override or (
                "demo-scripted-v1" if provider.provider_id == "demo" else self.settings.model
            )

            # Capture initial window client frame
            self._emit("companion", (CompanionState.THINKING, "Capturing target window..."))
            frame, cap_msg = self.capture_svc.capture(
                hwnd,
                crop=crop,
                masks=masks,
                hide_password_managers=self.settings.hide_password_managers,
            )
            if frame is None:
                self._emit("error", cap_msg)
                self._emit("companion", (CompanionState.ERROR, cap_msg))
                return

            if self._is_cancelled(my_gen):
                return

            # Validate window policy (Power User profile allows shell windows with high-risk confirmation!)
            power_user = self.settings.safety_profile == "power_user"
            wpol = self.policy.evaluate_window(frame.geometry, power_user_confirm=power_user)
            if wpol.decision == RiskDecision.BLOCK:
                self._emit("error", wpol.reason)
                self._emit("companion", (CompanionState.ERROR, wpol.reason))
                return

            app_label = sanitize_window_label(frame.geometry.process_name, frame.geometry.is_practice_window)
            run = RunRecord(
                task=redact_secrets(task, secrets),
                provider=provider.provider_id,
                model_id=model_id,
                mode=mode,
                target_app_label=app_label,
                destination_disclosure=provider.disclosure_text(),
                images_saved=self.settings.save_images_opt_in,
            )
            self._active_run = run
            self._emit("run_started", run)

            # Outgoing consent check BEFORE any cloud frame leaves memory
            is_local = provider.provider_id in ("demo", "ollama")
            if self.settings.require_outgoing_consent and not is_local and not skip_consent:
                pc = PendingConsent(
                    frame=frame,
                    task=run.task,
                    destination=run.destination_disclosure,
                    event=threading.Event(),
                )
                with self._lock:
                    self._pending_consent = pc
                self._emit("consent_required", pc)
                self._emit("status", "Waiting for outgoing image consent...")
                pc.event.wait()
                with self._lock:
                    self._pending_consent = None
                if self._is_cancelled(my_gen) or not pc.allowed:
                    run.stop_reason = self._emergency_reason or "Outgoing image consent denied"
                    self._emit("status", run.stop_reason)
                    return

            # Check instant command fast-path (<1ms, zero API cost — Freefall parity!)
            if self.settings.enable_instant_commands:
                icmd = self.instant.match(task)
                if icmd is not None and icmd.kind == "open" and icmd.target:
                    ok_open, msg_open = self.adapter.open_target(icmd.target)
                    run.steps.append(
                        StepRecord(
                            step_index=1,
                            mode=mode,
                            source="instant",
                            sanitized_action=f"open '{icmd.target}'",
                            action_type="open",
                            target_label=icmd.target,
                            expected_change=f"Open {icmd.target}",
                            reason="Instant command (no AI call)",
                            approval_decision="auto-instant",
                            error=None if ok_open else msg_open,
                        )
                    )
                    run.stop_reason = msg_open
                    self._emit("companion", (CompanionState.DONE if ok_open else CompanionState.ERROR, msg_open))
                    return
                if icmd is not None and icmd.kind == "hotkey" and icmd.chord:
                    hk_pol = self.policy.evaluate_hotkey(icmd.chord, power_user_confirm=power_user)
                    if hk_pol.decision == RiskDecision.BLOCK:
                        run.stop_reason = hk_pol.reason
                        run.steps.append(
                            StepRecord(
                                step_index=1,
                                mode=mode,
                                source="instant",
                                sanitized_action=f"blocked hotkey {icmd.chord}",
                                action_type="hotkey",
                                target_label=icmd.chord,
                                expected_change="Blocked",
                                reason=hk_pol.reason,
                                approval_decision="blocked",
                                policy_category=hk_pol.category,
                            )
                        )
                        self._emit("error", hk_pol.reason)
                        return
                    exec_res = self.executor.execute_hotkey(icmd.chord, mode, hwnd)
                    run.stop_reason = exec_res.message
                    run.steps.append(
                        StepRecord(
                            step_index=1,
                            mode=mode,
                            source="instant",
                            sanitized_action=f"hotkey {icmd.chord}",
                            action_type="hotkey",
                            target_label=icmd.chord,
                            expected_change=icmd.label,
                            reason="Instant command (no AI call)",
                            approval_decision="dry-run" if mode == ExecutionMode.DRY_RUN else "auto-instant",
                            clocks=ClockMetrics(observation_ms=frame.observation_ms, dispatch_ms=exec_res.dispatch_ms),
                            error=None if exec_res.ok else exec_res.message,
                        )
                    )
                    self._emit("companion", (CompanionState.DONE if exec_res.ok else CompanionState.ERROR, exec_res.message))
                    return

            # Main single-step Observe -> Plan -> Approve -> Act -> Verify loop
            t_run_start = time.monotonic()
            recent_verified: list[str] = []
            unchanged_count = 0
            app_notes = self.notes.get_for_app(frame.geometry.process_name) if self.settings.app_notes_enabled else []

            for step_idx in range(1, self.settings.max_steps + 1):
                if self._is_cancelled(my_gen):
                    run.stop_reason = self._emergency_reason or "Stopped by user"
                    break
                if (time.monotonic() - t_run_start) >= self.settings.max_duration_seconds:
                    run.stop_reason = f"Stopped: reached {int(self.settings.max_duration_seconds)}s duration limit"
                    break

                # Wait if paused
                while not self._pause_event.is_set():
                    if self._is_cancelled(my_gen):
                        break
                    time.sleep(0.05)
                if self._is_cancelled(my_gen):
                    run.stop_reason = self._emergency_reason or "Stopped by user"
                    break

                # Capture fresh frame for steps > 1
                if step_idx > 1:
                    frame, cap_msg = self.capture_svc.capture(
                        hwnd,
                        crop=crop,
                        masks=masks,
                        hide_password_managers=self.settings.hide_password_managers,
                    )
                    if frame is None:
                        run.stop_reason = f"Capture stopped: {cap_msg}"
                        break

                self._emit("frame_preview", frame)
                self._emit("companion", (CompanionState.THINKING, f"Step {step_idx}: planning..."))

                # Ask planner for ONE step (or use instant proposal on step 1)
                proposal: ActionProposal
                inf_ms = 0.0
                source_tag: str = "demo" if provider.provider_id == "demo" else "model"
                icmd1 = self.instant.match(task) if (step_idx == 1 and self.settings.enable_instant_commands) else None
                if icmd1 is not None and icmd1.kind == "proposal" and icmd1.proposal is not None:
                    proposal = icmd1.proposal
                    source_tag = "instant"
                else:
                    try:
                        proposal, inf_ms = provider.propose_next_step(
                            model=model_id,
                            image=frame.outgoing_image,
                            task=task,
                            recent_steps=recent_verified,
                            elements=frame.elements,
                            app_notes=app_notes,
                        )
                    except ProviderCallError as exc:
                        # Discard late error if user stopped
                        if self._is_cancelled(my_gen):
                            run.stop_reason = self._emergency_reason or "Stopped by user"
                            break
                        safe_err = redact_secrets(exc.message, secrets)
                        run.stop_reason = f"Model error ({exc.category}): {safe_err}"
                        self._emit("error", run.stop_reason)
                        self._emit("companion", (CompanionState.ERROR, safe_err))
                        break

                # Discard late response if stopped during API call!
                if self._is_cancelled(my_gen):
                    run.stop_reason = self._emergency_reason or "Stopped by user (late response discarded)"
                    break

                # Track any typed value in this step so raw typed values never leak to logs/artifacts
                step_secrets = list(secrets)
                if proposal.action == ActionType.TYPE_TEXT and proposal.text and len(proposal.text) >= 4:
                    step_secrets.append(proposal.text)
                    secrets.append(proposal.text)

                sanitized = redact_secrets(sanitize_action_summary(proposal), step_secrets)
                safe_expected = redact_secrets(proposal.expected_change, step_secrets)
                safe_reason = redact_secrets(proposal.reason, step_secrets)
                clocks = ClockMetrics(observation_ms=frame.observation_ms, inference_ms=inf_ms)

                # Handle done / ask_user
                if proposal.action == ActionType.DONE:
                    step = StepRecord(
                        step_index=step_idx,
                        mode=mode,
                        source=source_tag,  # type: ignore[arg-type]
                        sanitized_action=sanitized,
                        action_type=proposal.action.value,
                        target_label=proposal.target,
                        expected_change=safe_expected,
                        reason=safe_reason,
                        approval_decision="dry-run" if mode == ExecutionMode.DRY_RUN else "approved",
                        clocks=clocks,
                    )
                    run.steps.append(step)
                    self._emit("step_recorded", step)
                    run.stop_reason = f"Done: {redact_secrets(proposal.reason, secrets)}"
                    self._emit("companion", (CompanionState.DONE, proposal.reason))
                    if self.settings.speak_replies:
                        self.adapter.speak_text(proposal.reason)
                    break

                if proposal.action == ActionType.ASK_USER:
                    step = StepRecord(
                        step_index=step_idx,
                        mode=mode,
                        source=source_tag,  # type: ignore[arg-type]
                        sanitized_action=sanitized,
                        action_type=proposal.action.value,
                        target_label=proposal.target,
                        expected_change=safe_expected,
                        reason=safe_reason,
                        approval_decision="dry-run",
                        clocks=clocks,
                    )
                    run.steps.append(step)
                    self._emit("step_recorded", step)
                    run.stop_reason = f"Paused for user input: {redact_secrets(proposal.reason, secrets)}"
                    self._emit("companion", (CompanionState.PAUSED, proposal.reason))
                    break

                # Evaluate local safety policy gate
                pol = self.policy.evaluate_proposal(
                    proposal=proposal,
                    geometry=frame.geometry,
                    mode=mode,
                    elements=frame.elements,
                    allow_drive_mode=self.settings.allow_drive_mode,
                    power_user_confirm=power_user,
                )
                if pol.decision == RiskDecision.BLOCK:
                    step = StepRecord(
                        step_index=step_idx,
                        mode=mode,
                        source=source_tag,  # type: ignore[arg-type]
                        sanitized_action=sanitized,
                        action_type=proposal.action.value,
                        target_label=proposal.target,
                        expected_change=safe_expected,
                        reason=pol.reason,
                        approval_decision="blocked",
                        policy_category=pol.category,
                        clocks=clocks,
                    )
                    run.steps.append(step)
                    self._emit("step_recorded", step)
                    run.stop_reason = f"Blocked ({pol.category}): {pol.reason}"
                    self._emit("companion", (CompanionState.PAUSED, pol.reason))
                    break

                # Handle Guide / Dry-run (non-acting preview!)
                if mode in (ExecutionMode.DRY_RUN, ExecutionMode.GUIDE):
                    exec_res = self.executor.execute_step(
                        run_id=run.run_id,
                        frame=frame,
                        proposal=proposal,
                        mode=mode,
                        token=None,
                        cancel_check=lambda: self._is_cancelled(my_gen),
                    )
                    clocks.dispatch_ms = exec_res.dispatch_ms
                    if exec_res.annotation:
                        self._emit("guide_annotation", (exec_res.annotation, frame.geometry))
                    before_rel, _ = self.artifacts.store_step_images(
                        run.run_id, step_idx, frame.outgoing_image, None, self.settings.save_images_opt_in
                    )
                    step = StepRecord(
                        step_index=step_idx,
                        mode=mode,
                        source=source_tag,  # type: ignore[arg-type]
                        sanitized_action=sanitized,
                        action_type=proposal.action.value,
                        target_label=proposal.target,
                        expected_change=safe_expected,
                        reason=safe_reason,
                        approval_decision="dry-run" if mode == ExecutionMode.DRY_RUN else "guide-only",
                        policy_category=pol.category,
                        clocks=clocks,
                        before_image_rel=before_rel,
                    )
                    run.steps.append(step)
                    self._emit("step_recorded", step)
                    recent_verified.append(f"Previewed: {sanitized}")
                    if exec_res.target_screen_pos:
                        self._emit("companion_move", (exec_res.target_screen_pos[0], exec_res.target_screen_pos[1], proposal.target))
                    run.stop_reason = f"{mode.value.title()} preview completed (no OS input posted)"
                    self._emit("companion", (CompanionState.DONE, run.stop_reason))
                    break

                # Acting modes (Background / Drive): obtain SINGLE-USE action-bound approval!
                token = self.approvals.issue(
                    run_id=run.run_id,
                    step_index=step_idx,
                    geometry=frame.geometry,
                    frame_hash=frame.frame_hash,
                    proposal=proposal,
                    ttl_seconds=self.settings.approval_ttl_seconds,
                )
                auto_safe = (
                    self.settings.auto_approve_safe_steps
                    and not pol.requires_explicit_ack
                    and pol.category == "ordinary"
                )
                if auto_approve:
                    approval_decision = "approved"
                elif auto_safe:
                    approval_decision = "auto-safe"
                    self._emit("status", f"Hands-Free: auto-approved safe step {step_idx} ({proposal.target})")
                else:
                    pa = PendingApproval(
                        run_id=run.run_id,
                        step_index=step_idx,
                        frame=frame,
                        proposal=proposal,
                        token=token,
                        policy_reason=pol.reason,
                        policy_category=pol.category,
                        requires_explicit_ack=pol.requires_explicit_ack,
                        destination_disclosure=run.destination_disclosure,
                        task=run.task,
                        event=threading.Event(),
                    )
                    with self._lock:
                        self._pending_approval = pa
                    self._emit("approval_required", pa)
                    self._emit("companion", (CompanionState.PAUSED, f"Approve step {step_idx}: {proposal.target}"))
                    pa.event.wait()
                    with self._lock:
                        self._pending_approval = None
                    approval_decision = pa.decision

                if self._is_cancelled(my_gen) or approval_decision not in ("approved", "auto-safe"):
                    before_rel, _ = self.artifacts.store_step_images(
                        run.run_id, step_idx, frame.outgoing_image, None, self.settings.save_images_opt_in
                    )
                    step = StepRecord(
                        step_index=step_idx,
                        mode=mode,
                        source=source_tag,  # type: ignore[arg-type]
                        sanitized_action=sanitized,
                        action_type=proposal.action.value,
                        target_label=proposal.target,
                        expected_change=safe_expected,
                        reason=safe_reason,
                        approval_decision="rejected" if approval_decision == "rejected" else "cancelled",
                        policy_category=pol.category,
                        clocks=clocks,
                        before_image_rel=before_rel,
                    )
                    run.steps.append(step)
                    self._emit("step_recorded", step)
                    run.stop_reason = self._emergency_reason or f"User {approval_decision} step {step_idx} — zero input sent"
                    self._emit("companion", (CompanionState.PAUSED, run.stop_reason))
                    break

                # Execute exactly ONCE
                self._emit("companion", (CompanionState.WORKING, f"Acting: {proposal.target}"))
                exec_res = self.executor.execute_step(
                    run_id=run.run_id,
                    frame=frame,
                    proposal=proposal,
                    mode=mode,
                    token=token,
                    cancel_check=lambda: self._is_cancelled(my_gen),
                )
                clocks.dispatch_ms = exec_res.dispatch_ms
                if exec_res.target_screen_pos:
                    self._emit("companion_move", (exec_res.target_screen_pos[0], exec_res.target_screen_pos[1], proposal.target))

                if not exec_res.ok:
                    step = StepRecord(
                        step_index=step_idx,
                        mode=mode,
                        source=source_tag,  # type: ignore[arg-type]
                        sanitized_action=sanitized,
                        action_type=proposal.action.value,
                        target_label=proposal.target,
                        expected_change=safe_expected,
                        reason=safe_reason,
                        approval_decision="approved",
                        policy_category=pol.category,
                        clocks=clocks,
                        error=exec_res.message,
                    )
                    run.steps.append(step)
                    self._emit("step_recorded", step)
                    run.stop_reason = f"Execution aborted: {exec_res.message}"
                    self._emit("companion", (CompanionState.ERROR, exec_res.message))
                    break

                # Smart Settle Loop (Freefall parity): poll rapidly up to 540ms and stop as soon
                # as the window visibly updates (faster on snappy apps, reliable on Chromium/Win11!).
                t_app = time.perf_counter()
                after_frame = None
                for _poll in range(6):
                    if self._is_cancelled(my_gen):
                        break
                    time.sleep(0.09)
                    cand_frame, _ = self.capture_svc.capture(
                        hwnd,
                        crop=crop,
                        masks=masks,
                        hide_password_managers=self.settings.hide_password_managers,
                        include_elements=False,
                        scan_uia_passwords=False,
                    )
                    if cand_frame is not None:
                        after_frame = cand_frame
                        if image_change_ratio(frame.outgoing_image, cand_frame.outgoing_image) >= 0.0005:
                            break
                clocks.app_response_ms = round((time.perf_counter() - t_app) * 1000.0, 2)

                after_img = after_frame.outgoing_image if after_frame else frame.outgoing_image
                before_rel, after_rel = self.artifacts.store_step_images(
                    run.run_id, step_idx, frame.outgoing_image, after_img, self.settings.save_images_opt_in
                )

                # Verify expected change! Use optional fast verifier model when configured.
                verify_model = (
                    self.settings.verifier_model.strip()
                    if (provider.provider_id != "demo" and self.settings.verifier_model.strip())
                    else model_id
                )
                t_fb = time.perf_counter()
                ver = self.verifier.verify(
                    proposal=proposal,
                    before_image=frame.outgoing_image,
                    after_image=after_img,
                    provider=provider,
                    model=verify_model,
                    allow_visual_cloud=not self._is_cancelled(my_gen),
                    has_fast_verifier=bool(self.settings.verifier_model.strip()),
                )
                clocks.feedback_ms = round((time.perf_counter() - t_fb) * 1000.0, 2)

                step = StepRecord(
                    step_index=step_idx,
                    mode=mode,
                    source=source_tag,  # type: ignore[arg-type]
                    sanitized_action=sanitized,
                    action_type=proposal.action.value,
                    target_label=proposal.target,
                    expected_change=safe_expected,
                    reason=safe_reason,
                    approval_decision=approval_decision,
                    policy_category=pol.category,
                    verification=ver,
                    clocks=clocks,
                    before_image_rel=before_rel,
                    after_image_rel=after_rel,
                )
                run.steps.append(step)
                self._emit("step_recorded", step)

                # Instant single-step commands finish after verified execution
                if source_tag == "instant":
                    run.stop_reason = f"Instant command verified ({ver.verdict.value})"
                    self._emit("companion", (CompanionState.DONE, run.stop_reason))
                    break

                # Check unchanged frame counter (hard cap = 2 unchanged frames)
                if image_change_ratio(frame.outgoing_image, after_img) < 0.0005:
                    unchanged_count += 1
                else:
                    unchanged_count = 0

                if ver.verdict == VerificationVerdict.UNCERTAIN:
                    # Founder Labs #21: NEVER repeat an uncertain click!
                    run.stop_reason = f"Paused: verification uncertain — {ver.evidence}"
                    self._emit("companion", (CompanionState.PAUSED, "Verification uncertain — paused"))
                    break
                if ver.verdict == VerificationVerdict.FAILED:
                    run.stop_reason = f"Verification failed: {ver.evidence}"
                    self._emit("companion", (CompanionState.ERROR, "Verification failed"))
                    break
                if unchanged_count >= self.settings.max_unchanged_frames:
                    run.stop_reason = f"Stopped: {unchanged_count} unchanged frames detected"
                    self._emit("companion", (CompanionState.PAUSED, run.stop_reason))
                    break

                recent_verified.append(f"Verified ({ver.method}): {sanitized}")
            else:
                run.stop_reason = f"Stopped: reached maximum of {self.settings.max_steps} steps"
                self._emit("companion", (CompanionState.PAUSED, run.stop_reason))

        except Exception as exc:
            safe_exc = redact_secrets(str(exc), secrets)
            if run:
                run.stop_reason = f"Unexpected error: {safe_exc[:220]}"
            self._emit("error", safe_exc[:220])
            self._emit("companion", (CompanionState.ERROR, safe_exc[:160]))
        finally:
            self.adapter.release_all_inputs()
            if run is not None:
                run.ended_at = time.time()
                try:
                    self.artifacts.save_run(run, extra_secrets=secrets)
                except Exception:
                    pass
                self._emit("run_finished", run)
            with self._lock:
                self._running = False
                self._pending_approval = None
                self._pending_consent = None
