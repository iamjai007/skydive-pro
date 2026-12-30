"""Single-step executor enforcing mode isolation, token consumption, and state rechecks."""

from __future__ import annotations

import time
from dataclasses import dataclass

from .capture import CapturedFrame, crop_relative_to_client_px, crop_relative_to_screen_px
from .models import ActionProposal, ActionType, ApprovalToken, ExecutionMode, GuideAnnotation, GuideAnnotationKind, UIElementInfo, WindowGeometry
from .platform.base import DesktopAdapter
from .policy import ApprovalRegistry


@dataclass
class ExecutionResult:
    ok: bool
    message: str
    dispatch_ms: float
    target_screen_pos: tuple[int, int] | None = None
    annotation: GuideAnnotation | None = None


class StepExecutor:
    """Executes at most one approved action after full focus/geometry/token recheck."""

    def __init__(self, adapter: DesktopAdapter, approvals: ApprovalRegistry) -> None:
        self._adapter = adapter
        self._approvals = approvals

    def _resolve_element(self, proposal: ActionProposal, elements: list[UIElementInfo]) -> UIElementInfo | None:
        if not proposal.element_id:
            return None
        for el in elements:
            if el.element_id == proposal.element_id:
                return el
        return None

    def execute_step(
        self,
        *,
        run_id: str,
        frame: CapturedFrame,
        proposal: ActionProposal,
        mode: ExecutionMode,
        token: ApprovalToken | None,
        cancel_check=None,
    ) -> ExecutionResult:
        t0 = time.perf_counter()

        def _ms() -> float:
            return round((time.perf_counter() - t0) * 1000.0, 2)

        if cancel_check and cancel_check():
            return ExecutionResult(ok=False, message="Cancelled before dispatch", dispatch_ms=_ms())

        # Non-acting / direct target launch states
        if proposal.action in (ActionType.DONE, ActionType.ASK_USER):
            return ExecutionResult(ok=True, message=proposal.reason, dispatch_ms=_ms())
        if proposal.action == ActionType.WAIT:
            wait_s = min(5.0, max(0.1, (proposal.wait_ms or 500) / 1000.0))
            end = time.monotonic() + wait_s
            while time.monotonic() < end:
                if cancel_check and cancel_check():
                    return ExecutionResult(ok=False, message="Cancelled during wait", dispatch_ms=_ms())
                time.sleep(0.05)
            return ExecutionResult(ok=True, message=f"Waited {int(wait_s * 1000)}ms", dispatch_ms=_ms())

        # Compute target screen coordinates accounting for crop, DPI, and monitor origin
        elem = self._resolve_element(proposal, frame.elements)
        target_pos: tuple[int, int] | None = None
        target_pos2: tuple[int, int] | None = None
        client_xy: tuple[int, int] | None = None
        if proposal.x is not None and proposal.y is not None:
            client_xy = crop_relative_to_client_px(
                proposal.x, proposal.y, frame.crop, frame.geometry.client_width, frame.geometry.client_height
            )
            # Smart Element Snap: if element_id #N is verified and click is within 18px of its border,
            # snap safely to its exact center to eliminate minor vision rounding misses.
            if (
                elem is not None
                and not elem.is_password
                and proposal.action in (ActionType.CLICK, ActionType.DOUBLE_CLICK, ActionType.RIGHT_CLICK)
            ):
                cx_raw, cy_raw = client_xy
                pad = 18
                inside_expanded = (
                    (elem.left - pad) <= cx_raw <= (elem.right + pad)
                    and (elem.top - pad) <= cy_raw <= (elem.bottom + pad)
                )
                inside_strict = elem.left <= cx_raw <= elem.right and elem.top <= cy_raw <= elem.bottom
                if inside_expanded and not inside_strict:
                    ec = elem.center_px()
                    client_xy = (
                        max(0, min(frame.geometry.client_width - 1, ec[0])),
                        max(0, min(frame.geometry.client_height - 1, ec[1])),
                    )
                    target_pos = (frame.geometry.client_left + client_xy[0], frame.geometry.client_top + client_xy[1])
            if target_pos is None:
                target_pos = crop_relative_to_screen_px(
                    proposal.x,
                    proposal.y,
                    frame.crop,
                    frame.geometry,
                    logical_image_size=frame.raw_image.size,
                )
        if proposal.x2 is not None and proposal.y2 is not None:
            target_pos2 = crop_relative_to_screen_px(
                proposal.x2,
                proposal.y2,
                frame.crop,
                frame.geometry,
                logical_image_size=frame.raw_image.size,
            )

        # Dry-run: preview only, NEVER posts input
        if mode == ExecutionMode.DRY_RUN:
            return ExecutionResult(
                ok=True,
                message=f"[Dry-run] Would execute {proposal.action.value} on '{proposal.target}' (no input posted)",
                dispatch_ms=_ms(),
                target_screen_pos=target_pos,
            )

        # Guide mode: emit visual annotation only, NEVER posts input
        if mode == ExecutionMode.GUIDE:
            ann = GuideAnnotation(
                kind=GuideAnnotationKind.CIRCLE if proposal.action == ActionType.CLICK else GuideAnnotationKind.HIGHLIGHT,
                x=proposal.x if proposal.x is not None else 0.5,
                y=proposal.y if proposal.y is not None else 0.5,
                label=proposal.target,
            )
            return ExecutionResult(
                ok=True,
                message=f"[Guide] Highlighted '{proposal.target}' — no input posted",
                dispatch_ms=_ms(),
                target_screen_pos=target_pos,
                annotation=ann,
            )

        # Acting modes (Background / Drive): single-use approval token is MANDATORY
        if token is None:
            return ExecutionResult(ok=False, message="Refused: missing single-use approval token", dispatch_ms=_ms())

        # Re-read live geometry BEFORE consuming token or sending input (Founder Labs #19)
        live_geom = self._adapter.get_window_geometry(frame.geometry.hwnd)
        if live_geom is None:
            return ExecutionResult(ok=False, message="Target window closed before execution", dispatch_ms=_ms())

        ok_geom, geom_msg = frame.geometry.matches_state(live_geom)
        if not ok_geom:
            return ExecutionResult(ok=False, message=f"Aborted before input: {geom_msg}", dispatch_ms=_ms())

        ok_tok, tok_msg = self._approvals.validate_and_consume(
            token,
            run_id=run_id,
            geometry=live_geom,
            frame_hash=frame.frame_hash,
            proposal=proposal,
        )
        if not ok_tok:
            return ExecutionResult(ok=False, message=f"Approval invalidated: {tok_msg}", dispatch_ms=_ms())

        if cancel_check and cancel_check():
            return ExecutionResult(ok=False, message="Cancelled immediately prior to dispatch", dispatch_ms=_ms())

        # Handle open_target after single-use token validation
        if proposal.action == ActionType.OPEN_TARGET:
            ok, msg = self._adapter.open_target(proposal.open_uri or "")
            return ExecutionResult(ok=ok, message=msg, dispatch_ms=_ms())

        # Background mode: dispatch directly inside target window without moving physical cursor
        if mode == ExecutionMode.BACKGROUND:
            if proposal.action == ActionType.CLICK:
                assert client_xy is not None
                ok, msg = self._adapter.click_background(live_geom.hwnd, client_xy[0], client_xy[1], elem)
                return ExecutionResult(ok=ok, message=msg, dispatch_ms=_ms(), target_screen_pos=target_pos)
            if proposal.action == ActionType.DOUBLE_CLICK:
                assert client_xy is not None
                self._adapter.click_background(live_geom.hwnd, client_xy[0], client_xy[1], elem)
                ok, msg = self._adapter.click_background(live_geom.hwnd, client_xy[0], client_xy[1], elem)
                return ExecutionResult(ok=ok, message=f"Double-click: {msg}", dispatch_ms=_ms(), target_screen_pos=target_pos)
            if proposal.action == ActionType.RIGHT_CLICK:
                return ExecutionResult(ok=False, message="Right-click requires Drive mode", dispatch_ms=_ms(), target_screen_pos=target_pos)
            if proposal.action == ActionType.DRAG:
                return ExecutionResult(ok=False, message="Drag requires Drive mode", dispatch_ms=_ms(), target_screen_pos=target_pos)
            if proposal.action == ActionType.TYPE_TEXT:
                assert proposal.text is not None
                ok, msg = self._adapter.type_background(live_geom.hwnd, proposal.text, elem)
                return ExecutionResult(ok=ok, message=msg, dispatch_ms=_ms(), target_screen_pos=target_pos)
            if proposal.action == ActionType.PRESS_KEY:
                ok, msg = self._adapter.press_hotkey(proposal.key_chord or "")
                return ExecutionResult(ok=ok, message=msg, dispatch_ms=_ms(), target_screen_pos=target_pos)
            if proposal.action == ActionType.SCROLL:
                cx = client_xy[0] if client_xy else live_geom.client_width // 2
                cy = client_xy[1] if client_xy else live_geom.client_height // 2
                ok, msg = self._adapter.scroll_background(live_geom.hwnd, cx, cy, proposal.delta or 0)
                return ExecutionResult(ok=ok, message=msg, dispatch_ms=_ms(), target_screen_pos=target_pos)

        # Drive mode: restore target, verify foreground focus, check geometry again, then SendInput
        ok_focus, focus_msg = self._adapter.restore_and_focus(live_geom.hwnd)
        if not ok_focus:
            return ExecutionResult(ok=False, message=f"Focus check failed: {focus_msg}", dispatch_ms=_ms())

        if self._adapter.get_foreground_window() != live_geom.hwnd:
            return ExecutionResult(
                ok=False,
                message="Aborted: foreground window changed after focus restore",
                dispatch_ms=_ms(),
            )

        recheck_geom = self._adapter.get_window_geometry(live_geom.hwnd)
        if recheck_geom is None:
            return ExecutionResult(ok=False, message="Target window vanished after focus restore", dispatch_ms=_ms())
        ok_geom2, geom_msg2 = frame.geometry.matches_state(recheck_geom)
        if not ok_geom2:
            return ExecutionResult(ok=False, message=f"Aborted after focus restore: {geom_msg2}", dispatch_ms=_ms())

        if cancel_check and cancel_check():
            return ExecutionResult(ok=False, message="Cancelled before SendInput", dispatch_ms=_ms())

        if proposal.action == ActionType.CLICK:
            assert target_pos is not None
            ok, msg = self._adapter.click_screen(target_pos[0], target_pos[1])
            return ExecutionResult(ok=ok, message=msg, dispatch_ms=_ms(), target_screen_pos=target_pos)
        if proposal.action == ActionType.DOUBLE_CLICK:
            assert target_pos is not None
            ok, msg = self._adapter.click_screen(target_pos[0], target_pos[1], button="left", double=True)
            return ExecutionResult(ok=ok, message=msg, dispatch_ms=_ms(), target_screen_pos=target_pos)
        if proposal.action == ActionType.RIGHT_CLICK:
            assert target_pos is not None
            ok, msg = self._adapter.click_screen(target_pos[0], target_pos[1], button="right", double=False)
            return ExecutionResult(ok=ok, message=msg, dispatch_ms=_ms(), target_screen_pos=target_pos)
        if proposal.action == ActionType.DRAG:
            assert target_pos is not None and target_pos2 is not None
            ok, msg = self._adapter.drag_screen(target_pos[0], target_pos[1], target_pos2[0], target_pos2[1])
            return ExecutionResult(ok=ok, message=msg, dispatch_ms=_ms(), target_screen_pos=target_pos2)
        if proposal.action == ActionType.PRESS_KEY:
            ok, msg = self._adapter.press_hotkey(proposal.key_chord or "")
            return ExecutionResult(ok=ok, message=msg, dispatch_ms=_ms(), target_screen_pos=target_pos)
        if proposal.action == ActionType.TYPE_TEXT:
            assert proposal.text is not None
            ok, msg = self._adapter.type_text_foreground(proposal.text)
            return ExecutionResult(ok=ok, message=msg, dispatch_ms=_ms(), target_screen_pos=target_pos)
        if proposal.action == ActionType.SCROLL:
            sx, sy = target_pos or (
                recheck_geom.client_left + recheck_geom.client_width // 2,
                recheck_geom.client_top + recheck_geom.client_height // 2,
            )
            ok, msg = self._adapter.scroll_screen(sx, sy, proposal.delta or 0)
            return ExecutionResult(ok=ok, message=msg, dispatch_ms=_ms(), target_screen_pos=target_pos)

        return ExecutionResult(ok=False, message=f"Unsupported action '{proposal.action}'", dispatch_ms=_ms())

    def execute_hotkey(self, chord: str, mode: ExecutionMode, hwnd: int) -> ExecutionResult:
        t0 = time.perf_counter()
        if mode in (ExecutionMode.DRY_RUN, ExecutionMode.GUIDE):
            return ExecutionResult(
                ok=True,
                message=f"[{mode.value}] Would press hotkey '{chord}'",
                dispatch_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
        if mode == ExecutionMode.DRIVE:
            ok_f, msg_f = self._adapter.restore_and_focus(hwnd)
            if not ok_f:
                return ExecutionResult(ok=False, message=msg_f, dispatch_ms=round((time.perf_counter() - t0) * 1000.0, 2))
        ok, msg = self._adapter.press_hotkey(chord)
        return ExecutionResult(ok=ok, message=msg, dispatch_ms=round((time.perf_counter() - t0) * 1000.0, 2))
