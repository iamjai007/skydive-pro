"""Freefall-inspired <1ms instant command parser (zero AI call, zero API cost).

Matches deterministic everyday voice/text commands locally and converts them into
either strict ``ActionProposal`` objects or safe local hotkey/open commands — all
routed through the EXACT same safety gate, approval binding, and mode rules!
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass

from .models import ActionProposal, ActionType


@dataclass(frozen=True)
class InstantCommand:
    kind: str  # "proposal" | "hotkey" | "open"
    label: str
    proposal: ActionProposal | None = None
    chord: str | None = None
    target: str | None = None
    scroll_delta: int | None = None


_DOMAIN_RE = re.compile(r"^[a-z0-9][a-z0-9\-]*(?:\.[a-z0-9\-]+)+(?:/\S*)?$", re.IGNORECASE)
_QUOTED_TYPE_RE = re.compile(r'^(?:type|enter|write)(?:\s+exact(?:ly)?)?\s+["\'](.+?)["\']$', re.IGNORECASE)
_PLAIN_TYPE_RE = re.compile(r"^(?:type|enter|write)\s+(.+)$", re.IGNORECASE)
_SCROLL_RE = re.compile(r"^scroll\s+(up|down)(?:\s+(?:by\s+)?(\d+|a\s+bit|a\s+little))?$", re.IGNORECASE)
_PRESS_RE = re.compile(r"^press\s+([a-z0-9+\- ]+)$", re.IGNORECASE)
_OPEN_RE = re.compile(r"^open\s+(?:the\s+)?(.+?)(?:\s+folder)?\.?$", re.IGNORECASE)
_MINIMIZE_ALL_RE = re.compile(
    r"^(?:please\s+)?(?:minimize|hide)\s+(?:all|every|everything)(?:\s+(?:the\s+)?(?:windows?|tabs?|apps?|screens?))?(?:\s+(?:that\s+)?you\s+see|\s+open|\s+now)?$",
    re.IGNORECASE,
)
_SHOW_DESKTOP_RE = re.compile(r"^(?:please\s+)?(?:show|go\s+to)\s+(?:the\s+)?desktop$", re.IGNORECASE)
_RESTORE_ALL_RE = re.compile(
    r"^(?:please\s+)?(?:restore|unminimize|bring\s+back)\s+(?:all|every|everything)(?:\s+(?:the\s+)?(?:windows?|tabs?|apps?))?$",
    re.IGNORECASE,
)


class InstantCommandMatcher:
    """Fast local grammar matcher with Freefall's 'again' / 'a little more' memory."""

    def __init__(self, repeat_window_seconds: float = 15.0) -> None:
        self._repeat_window = repeat_window_seconds
        self._last_scroll_delta: int | None = None
        self._last_scroll_at: float = 0.0

    def match(self, raw_text: str) -> InstantCommand | None:
        text = (raw_text or "").strip()
        if not text:
            return None
        low = text.lower().rstrip("!.?")

        # Repeat scroll within 15s (Freefall parity!)
        if low in ("again", "more", "scroll again") and self._last_scroll_delta is not None:
            if time.monotonic() - self._last_scroll_at <= self._repeat_window:
                d = self._last_scroll_delta
                self._last_scroll_at = time.monotonic()
                return InstantCommand(
                    kind="proposal",
                    label=f"Repeat scroll ({d})",
                    proposal=ActionProposal(
                        action=ActionType.SCROLL,
                        target="Active window",
                        delta=d,
                        expected_change="Window scrolls further in same direction",
                        reason=f"Instant repeat scroll ({d})",
                    ),
                    scroll_delta=d,
                )

        if low in ("a little more", "slightly more", "scroll a little more") and self._last_scroll_delta is not None:
            if time.monotonic() - self._last_scroll_at <= self._repeat_window:
                d = 1 if self._last_scroll_delta > 0 else -1
                self._last_scroll_at = time.monotonic()
                return InstantCommand(
                    kind="proposal",
                    label=f"Small repeat scroll ({d})",
                    proposal=ActionProposal(
                        action=ActionType.SCROLL,
                        target="Active window",
                        delta=d,
                        expected_change="Window scrolls slightly further",
                        reason=f"Instant small repeat scroll ({d})",
                    ),
                    scroll_delta=d,
                )

        # Scroll up/down
        m = _SCROLL_RE.match(low)
        if m:
            direction = m.group(1)
            amt_raw = (m.group(2) or "").strip()
            if amt_raw in ("a bit", "a little"):
                mag = 1
            elif amt_raw.isdigit():
                mag = max(1, min(10, int(amt_raw)))
            else:
                mag = 3
            delta = mag if direction == "down" else -mag
            self._last_scroll_delta = delta
            self._last_scroll_at = time.monotonic()
            return InstantCommand(
                kind="proposal",
                label=f"Scroll {direction} {mag}",
                proposal=ActionProposal(
                    action=ActionType.SCROLL,
                    target="Active window",
                    delta=delta,
                    expected_change=f"Content scrolls {direction}",
                    reason=f"Instant command: scroll {direction} {mag}",
                ),
                scroll_delta=delta,
            )

        # Common navigation & zoom hotkeys
        hotkey_aliases: dict[str, tuple[str, str]] = {
            "next tab": ("ctrl+tab", "Next tab"),
            "previous tab": ("ctrl+shift+tab", "Previous tab"),
            "prev tab": ("ctrl+shift+tab", "Previous tab"),
            "zoom in": ("ctrl+=", "Zoom in"),
            "zoom out": ("ctrl+-", "Zoom out"),
            "new tab": ("ctrl+t", "New tab"),
            "refresh": ("ctrl+r", "Refresh"),
            "reload": ("ctrl+r", "Reload"),
            "undo": ("ctrl+z", "Undo"),
            "minimize everything": ("win+d", "Show desktop / minimize all"),
            "minimize all": ("win+d", "Show desktop / minimize all"),
            "minimize all windows": ("win+d", "Show desktop / minimize all"),
            "show desktop": ("win+d", "Show desktop"),
            "hide all windows": ("win+d", "Show desktop / hide all windows"),
            "restore everything": ("win+shift+m", "Restore minimized windows"),
            "restore all": ("win+shift+m", "Restore minimized windows"),
            "restore all windows": ("win+shift+m", "Restore minimized windows"),
            "unminimize all": ("win+shift+m", "Restore minimized windows"),
        }
        if low in hotkey_aliases:
            chord, desc = hotkey_aliases[low]
            return InstantCommand(kind="hotkey", label=desc, chord=chord)

        if _MINIMIZE_ALL_RE.match(low) or _SHOW_DESKTOP_RE.match(low):
            return InstantCommand(kind="hotkey", label="Show desktop / minimize all", chord="win+d")

        if _RESTORE_ALL_RE.match(low):
            return InstantCommand(kind="hotkey", label="Restore minimized windows", chord="win+shift+m")

        # Explicit press chord (blocked categories still checked by policy!)
        m = _PRESS_RE.match(low)
        if m:
            raw_chord = m.group(1).replace(" ", "+").replace("command", "cmd")
            # Normalize e.g. control+t -> ctrl+t
            raw_chord = raw_chord.replace("control", "ctrl")
            return InstantCommand(kind="hotkey", label=f"Press {raw_chord}", chord=raw_chord)

        # Exact quoted typing (prevents AI rephrasing — @harsha_verse tip!)
        m = _QUOTED_TYPE_RE.match(text)
        if m:
            exact = m.group(1)[:500]
            return InstantCommand(
                kind="proposal",
                label=f"Type exact quoted text ({len(exact)} chars)",
                proposal=ActionProposal(
                    action=ActionType.TYPE_TEXT,
                    target="Focused field",
                    text=exact,
                    expected_change="Focused field contains requested text",
                    reason="Instant command: type exact quoted text",
                ),
            )

        # Plain short typing if it doesn't sound like a multi-step instruction
        m = _PLAIN_TYPE_RE.match(text)
        if m:
            candidate = m.group(1).strip()
            if len(candidate) <= 120 and not any(sep in candidate.lower() for sep in (" then ", " and press ", " and click ")):
                return InstantCommand(
                    kind="proposal",
                    label=f"Type text ({len(candidate)} chars)",
                    proposal=ActionProposal(
                        action=ActionType.TYPE_TEXT,
                        target="Focused field",
                        text=candidate,
                        expected_change="Focused field contains requested text",
                        reason="Instant command: type text",
                    ),
                )

        # Open allowlisted app, folder, or domain
        m = _OPEN_RE.match(text)
        if m:
            dest = m.group(1).strip().strip('"').strip("'")
            if dest.lower() in (
                "notepad",
                "calculator",
                "calc",
                "paint",
                "explorer",
                "file explorer",
                "settings",
                "downloads",
                "documents",
                "desktop",
                "edge",
                "chrome",
            ):
                return InstantCommand(kind="open", label=f"Open {dest}", target=dest)
            if _DOMAIN_RE.match(dest.rstrip(".")):
                clean = dest.rstrip(".")
                return InstantCommand(kind="open", label=f"Open https://{clean}", target=f"https://{clean}")

        return None
