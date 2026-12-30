"""Local safety policy gate & single-use action-bound ApprovalToken manager.

Enforces Founder Labs rules #19-#20 + Freefall safety rules:
- Blocks password fields, payments, sending, deletion, shell/terminal access,
  permission dialogs, security/registry changes, and UAC/elevated targets.
- Hands blocked actions cleanly to the user for manual execution.
- Binds EVERY approval token to: (run_id, window_hwnd, window_pid, frame_hash,
  action_digest, expires_at). Single-use only!
- Blocks destructive hotkeys (Alt+F4, Ctrl+W, Ctrl+Q, Win+R, Ctrl+Shift+Esc).
"""

from __future__ import annotations

import re
import time

from .models import (
    ActionProposal,
    ActionType,
    ApprovalToken,
    ExecutionMode,
    PolicyCheckResult,
    RiskDecision,
    UIElementInfo,
    WindowGeometry,
)

# Categories strictly blocked from automated execution (manual handoff required)
_BLOCK_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "credentials",
        re.compile(
            r"\b(password|passcode|pin\s*code|api\s*key|secret\s*key|login|sign\s*in|2fa|otp|verification\s*code|auth\s*code|credential)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "payment",
        re.compile(
            r"\b(pay|payment|checkout|purchase|buy\s+now|place\s+order|credit\s*card|debit\s*card|cvv|cvc|iban|wire\s*transfer|upi|billing|subscribe)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "sending",
        re.compile(
            r"\b(send\s+(?:email|mail|message|dm|reply|sms)|post\s+tweet|publish|submit\s+order|confirm\s+send|\bsend\b)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "deletion",
        re.compile(
            r"\b(delete|remove\s+permanently|empty\s+trash|empty\s+recycle|format\s+drive|uninstall|wipe|erase|destroy|rm\s+-rf|drop\s+table)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "shell_access",
        re.compile(
            r"\b(powershell|cmd\.exe|command\s+prompt|terminal|bash|wsl|shell|run\s+dialog|regedit|registry|sudo|invoke-expression)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "security_permission",
        re.compile(
            r"\b(uac|user\s+account\s+control|permission\s+dialog|firewall|defender|antivirus|allow\s+access|grant\s+permission|security\s+settings|disable\s+protection|install\s+certificate)\b",
            re.IGNORECASE,
        ),
    ),
]

_BLOCKED_PROCESSES: frozenset[str] = frozenset(
    {
        "powershell.exe",
        "pwsh.exe",
        "cmd.exe",
        "wt.exe",
        "windowsterminal.exe",
        "bash.exe",
        "wsl.exe",
        "regedit.exe",
        "mmc.exe",
        "consent.exe",
        "taskmgr.exe",
        "secpol.msc",
    }
)

_BLOCKED_HOTKEYS: frozenset[str] = frozenset(
    {
        "alt+f4",
        "ctrl+q",
        "ctrl+w",
        "ctrl+f4",
        "win+r",
        "win+x",
        "ctrl+shift+esc",
        "ctrl+alt+del",
        "ctrl+alt+delete",
    }
)


class SafetyPolicy:
    """Evaluates proposals, hotkeys, and target windows against local safety rules."""

    def evaluate_window(self, geometry: WindowGeometry, power_user_confirm: bool = False) -> PolicyCheckResult:
        # Windows UIPI strictly prevents standard-user input into elevated/UAC windows.
        if geometry.is_elevated:
            return PolicyCheckResult(
                decision=RiskDecision.BLOCK,
                category="elevated_target",
                reason="Target window is elevated or UAC-protected (OS integrity boundary). Never requesting elevation.",
                requires_manual_handoff=True,
            )
        if geometry.is_password_manager:
            return PolicyCheckResult(
                decision=RiskDecision.BLOCK,
                category="password_manager",
                reason="Password manager / OS credential windows are protected from capture and automation.",
                requires_manual_handoff=True,
            )
        if geometry.process_name.lower() in _BLOCKED_PROCESSES:
            if power_user_confirm:
                return PolicyCheckResult(
                    decision=RiskDecision.REQUIRE_APPROVAL,
                    category="shell_access",
                    reason=f"Power User: shell/admin app '{geometry.process_name}' requires explicit high-risk confirmation per step.",
                    requires_explicit_ack=True,
                )
            return PolicyCheckResult(
                decision=RiskDecision.BLOCK,
                category="shell_access",
                reason=f"Process '{geometry.process_name}' is a shell/admin tool (switch Safety Profile to Power User to allow with confirmation).",
                requires_manual_handoff=True,
            )
        return PolicyCheckResult(decision=RiskDecision.ALLOW, category="ordinary", reason="Ordinary window allowed")

    def evaluate_hotkey(self, chord: str, power_user_confirm: bool = False) -> PolicyCheckResult:
        norm = "+".join(sorted(p.strip().lower().replace("control", "ctrl") for p in chord.split("+") if p.strip()))
        raw_norm = "+".join(p.strip().lower().replace("control", "ctrl") for p in chord.split("+") if p.strip())
        if raw_norm in _BLOCKED_HOTKEYS or norm in {
            "+".join(sorted(b.split("+"))) for b in _BLOCKED_HOTKEYS
        }:
            if power_user_confirm:
                return PolicyCheckResult(
                    decision=RiskDecision.REQUIRE_APPROVAL,
                    category="destructive_shortcut",
                    reason=f"Power User: shortcut '{chord}' can close, quit, or escalate — explicit confirmation required.",
                    requires_explicit_ack=True,
                )
            return PolicyCheckResult(
                decision=RiskDecision.BLOCK,
                category="destructive_shortcut",
                reason=f"Shortcut '{chord}' can close, quit, or escalate (enable Power User profile to allow with confirmation).",
                requires_manual_handoff=True,
            )
        return PolicyCheckResult(
            decision=RiskDecision.REQUIRE_APPROVAL,
            category="hotkey",
            reason=f"Shortcut '{chord}' requires explicit approval",
        )

    def evaluate_proposal(
        self,
        proposal: ActionProposal,
        geometry: WindowGeometry,
        mode: ExecutionMode,
        elements: list[UIElementInfo] | None = None,
        allow_drive_mode: bool = False,
        power_user_confirm: bool = False,
    ) -> PolicyCheckResult:
        # 1. Window safety check first
        win_check = self.evaluate_window(geometry, power_user_confirm=power_user_confirm)
        if win_check.decision == RiskDecision.BLOCK:
            return win_check
        win_needs_ack = win_check.requires_explicit_ack

        # 2. Non-acting terminal states
        if proposal.action in (ActionType.DONE, ActionType.ASK_USER, ActionType.WAIT):
            return PolicyCheckResult(decision=RiskDecision.ALLOW, category="control", reason="Non-input action")

        # 3. Guide and Dry-run modes never execute OS input
        if mode in (ExecutionMode.DRY_RUN, ExecutionMode.GUIDE):
            return PolicyCheckResult(
                decision=RiskDecision.ALLOW,
                category=f"{mode.value}_preview",
                reason=f"{mode.value} mode only previews/annotates; no OS input posted",
            )

        # 4. Drive mode requires explicit user opt-in in Settings
        if mode == ExecutionMode.DRIVE and not allow_drive_mode:
            return PolicyCheckResult(
                decision=RiskDecision.BLOCK,
                category="drive_disabled",
                reason="Drive mode is disabled. Enable 'Allow Drive mode' in Settings first.",
                requires_manual_handoff=False,
            )

        # 5. Check referenced UI element for password flag
        if proposal.element_id and elements:
            for elem in elements:
                if elem.element_id == proposal.element_id and elem.is_password:
                    if power_user_confirm:
                        return PolicyCheckResult(
                            decision=RiskDecision.REQUIRE_APPROVAL,
                            category="credentials",
                            reason="Power User: referenced field is a password input — explicit confirmation required (value is never logged).",
                            requires_explicit_ack=True,
                        )
                    return PolicyCheckResult(
                        decision=RiskDecision.BLOCK,
                        category="credentials",
                        reason="Referenced element is a password field — handle manually (or enable Power User confirmation).",
                        requires_manual_handoff=True,
                    )

        # 6. Check press_key chords against destructive shortcut list
        if proposal.action == ActionType.PRESS_KEY and proposal.key_chord:
            hk_res = self.evaluate_hotkey(proposal.key_chord, power_user_confirm=power_user_confirm)
            if hk_res.decision == RiskDecision.BLOCK:
                return hk_res
            if hk_res.requires_explicit_ack:
                return hk_res

        # 7. Scan target, reason, and expected_change for sensitive categories
        combined_meta = f"{proposal.target} | {proposal.expected_change} | {proposal.reason}"
        for category, pat in _BLOCK_PATTERNS:
            if pat.search(combined_meta):
                if power_user_confirm:
                    return PolicyCheckResult(
                        decision=RiskDecision.REQUIRE_APPROVAL,
                        category=category,
                        reason=f"Power User HIGH RISK ({category}): explicit acknowledgment required before executing.",
                        requires_explicit_ack=True,
                    )
                return PolicyCheckResult(
                    decision=RiskDecision.BLOCK,
                    category=category,
                    reason=f"Blocked sensitive category '{category}' in Strict profile (switch to Power User profile to allow with explicit confirmation).",
                    requires_manual_handoff=True,
                )

        # Guard against typing shell-destructive commands
        if proposal.action == ActionType.TYPE_TEXT and proposal.text:
            if re.search(r"(rm\s+-rf|format\s+[a-z]:|del\s+/f\s+/s|remove-item\s+-recurse|invoke-expression)", proposal.text, re.I):
                if power_user_confirm:
                    return PolicyCheckResult(
                        decision=RiskDecision.REQUIRE_APPROVAL,
                        category="shell_access",
                        reason="Power User HIGH RISK: typed text resembles a destructive shell command — explicit acknowledgment required.",
                        requires_explicit_ack=True,
                    )
                return PolicyCheckResult(
                    decision=RiskDecision.BLOCK,
                    category="shell_access",
                    reason="Typed text resembles a destructive shell command — blocked in Strict profile.",
                    requires_manual_handoff=True,
                )

        # 8. Every acting step requires single-use action-bound approval!
        return PolicyCheckResult(
            decision=RiskDecision.REQUIRE_APPROVAL,
            category=win_check.category if win_needs_ack else "ordinary",
            reason=win_check.reason if win_needs_ack else "Requires single-use approval bound to this window, frame, and action",
            requires_explicit_ack=win_needs_ack,
        )


class ApprovalRegistry:
    """Issues and consumes single-use tokens bound to exact run/window/frame/action."""

    def __init__(self) -> None:
        self._tokens: dict[str, ApprovalToken] = {}

    def issue(
        self,
        *,
        run_id: str,
        step_index: int,
        geometry: WindowGeometry,
        frame_hash: str,
        proposal: ActionProposal,
        ttl_seconds: float = 45.0,
    ) -> ApprovalToken:
        token = ApprovalToken(
            run_id=run_id,
            step_index=step_index,
            window_hwnd=geometry.hwnd,
            window_pid=geometry.pid,
            frame_hash=frame_hash,
            action_digest=proposal.canonical_digest(),
            issued_at=time.time(),
            expires_at=time.time() + max(5.0, ttl_seconds),
            consumed=False,
            decision="approved",
        )
        self._tokens[token.token_id] = token
        return token

    def validate_and_consume(
        self,
        token: ApprovalToken,
        *,
        run_id: str,
        geometry: WindowGeometry,
        frame_hash: str,
        proposal: ActionProposal,
        now: float | None = None,
    ) -> tuple[bool, str]:
        stored = self._tokens.get(token.token_id)
        if stored is None:
            return False, "Unknown approval token"
        if stored.consumed:
            return False, "Approval token was already used (single-use enforced)"
        if stored.decision != "approved":
            return False, f"Approval token was {stored.decision}"
        ts = time.time() if now is None else now
        if ts > stored.expires_at:
            stored.consumed = True
            return False, "Approval token expired"
        if stored.run_id != run_id:
            return False, "Approval token does not match current run"
        if stored.window_hwnd != geometry.hwnd or stored.window_pid != geometry.pid:
            return False, "Approval token does not match current window/process"
        if stored.frame_hash != frame_hash:
            return False, "Screen frame changed since approval — invalidated"
        if stored.action_digest != proposal.canonical_digest():
            return False, "Action payload changed since approval — invalidated"

        stored.consumed = True
        return True, "Approval token verified and consumed"

    def revoke_all_for_run(self, run_id: str) -> None:
        for token in self._tokens.values():
            if token.run_id == run_id and not token.consumed:
                token.consumed = True
                token.decision = "cancelled"
