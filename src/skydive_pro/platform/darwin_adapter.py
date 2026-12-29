"""macOS native adapter stub implementing the DesktopAdapter contract.

Uses ScreenCaptureKit + Quartz + AXIsProcessTrusted APIs when executed on macOS
with ``pyobjc-framework-ScreenCaptureKit``, ``pyobjc-framework-Quartz``, and
``pyobjc-framework-Cocoa`` installed.

NOTE: Marked UNTESTED on this Windows build host per Founder Labs rule #25.
"""

from __future__ import annotations

from typing import Callable

from PIL import Image

from ..models import PermissionStatus, UIElementInfo, WindowGeometry
from .base import DesktopAdapter


class DarwinDesktopAdapter(DesktopAdapter):
    """macOS ScreenCaptureKit + Quartz adapter (untested on non-macOS hosts)."""

    @property
    def platform_name(self) -> str:
        return "macOS (ScreenCaptureKit / Quartz — UNTESTED on this host)"

    def list_windows(self, exclude_pids: set[int] | None = None) -> list[WindowGeometry]:
        try:
            import Quartz  # type: ignore

            opts = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
            info_list = Quartz.CGWindowListCopyWindowInfo(opts, Quartz.kCGNullWindowID) or []
            results: list[WindowGeometry] = []
            for info in info_list:
                if info.get("kCGWindowLayer", 0) != 0:
                    continue
                pid = int(info.get("kCGWindowOwnerPID", 0))
                if exclude_pids and pid in exclude_pids:
                    continue
                bounds = info.get("kCGWindowBounds") or {}
                w = int(bounds.get("Width", 0))
                h = int(bounds.get("Height", 0))
                if w < 80 or h < 60:
                    continue
                results.append(
                    WindowGeometry(
                        hwnd=int(info.get("kCGWindowNumber", 0)),
                        title=str(info.get("kCGWindowName", "")),
                        process_name=str(info.get("kCGWindowOwnerName", "App")),
                        pid=pid,
                        client_left=int(bounds.get("X", 0)),
                        client_top=int(bounds.get("Y", 0)),
                        client_width=w,
                        client_height=h,
                        dpi_scale=2.0,
                    )
                )
            return results
        except Exception:
            return []

    def get_window_geometry(self, hwnd: int) -> WindowGeometry | None:
        for w in self.list_windows():
            if w.hwnd == hwnd:
                return w
        return None

    def get_foreground_window(self) -> int:
        return 0

    def restore_and_focus(self, hwnd: int) -> tuple[bool, str]:
        return False, "macOS restore_and_focus requires testing on macOS host"

    def capture_client_area(self, hwnd: int) -> tuple[Image.Image | None, WindowGeometry | None, str]:
        return None, None, "macOS ScreenCaptureKit capture requires macOS 14+ runtime verification"

    def list_ui_elements(self, hwnd: int, max_elements: int = 80) -> list[UIElementInfo]:
        return []

    def find_password_field_boxes(self, hwnd: int) -> list[tuple[int, int, int, int]]:
        return []

    def click_screen(self, x: int, y: int, button: str = "left", double: bool = False) -> tuple[bool, str]:
        return False, "macOS Quartz input requires AXIsProcessTrusted verification on macOS"

    def type_text_foreground(self, text: str) -> tuple[bool, str]:
        return False, "macOS Quartz typing requires AXIsProcessTrusted verification on macOS"

    def scroll_screen(self, x: int, y: int, delta: int) -> tuple[bool, str]:
        return False, "macOS Quartz scroll requires AXIsProcessTrusted verification on macOS"

    def press_hotkey(self, chord: str) -> tuple[bool, str]:
        return False, "macOS hotkey dispatch requires AXIsProcessTrusted verification on macOS"

    def release_all_inputs(self) -> None:
        return None

    def get_cursor_pos(self) -> tuple[int, int]:
        return (0, 0)

    def open_target(self, target: str) -> tuple[bool, str]:
        return False, "macOS open_target requires macOS runtime"

    def check_permissions(self) -> list[PermissionStatus]:
        return [
            PermissionStatus(
                key="capture",
                title="Screen & System Audio Recording",
                status="untested",
                detail="Run on macOS 14+ with ScreenCaptureKit to verify",
                why_needed="Captures the selected window client area",
                settings_target="x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture",
            ),
            PermissionStatus(
                key="input",
                title="Accessibility (AXIsProcessTrusted)",
                status="untested",
                detail="Run on macOS 14+ to verify AXIsProcessTrusted",
                why_needed="Dispatches Quartz events after single-use approval",
                settings_target="x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility",
            ),
            PermissionStatus(
                key="emergency_stop",
                title="Emergency Stop",
                status="untested",
                detail="Untested on this host",
                why_needed="Stops all actions immediately on Double-Esc",
            ),
        ]

    def start_emergency_monitor(
        self,
        on_emergency_stop: Callable[[str], None],
        on_user_takeover: Callable[[str], None] | None = None,
        pointer_tolerance_px: int = 28,
    ) -> tuple[bool, str]:
        return False, "macOS emergency monitor is untested on non-macOS hosts"

    def stop_emergency_monitor(self) -> None:
        return None
