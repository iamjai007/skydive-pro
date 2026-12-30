"""Abstract desktop adapter protocol separating OS specifics from agent logic."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Callable

from PIL import Image

from ..models import PermissionStatus, UIElementInfo, WindowGeometry


class DesktopAdapter(ABC):
    """Cross-platform contract for window enumeration, capture, input, UIA, and safety stop."""

    @property
    @abstractmethod
    def platform_name(self) -> str:
        """Human-readable platform identifier."""

    @abstractmethod
    def list_windows(self, exclude_pids: set[int] | None = None) -> list[WindowGeometry]:
        """List eligible visible top-level windows."""

    @abstractmethod
    def get_window_geometry(self, hwnd: int) -> WindowGeometry | None:
        """Return fresh geometry, process identity, DPI scale, and elevation status."""

    @abstractmethod
    def get_foreground_window(self) -> int:
        """Return handle of the currently focused foreground window."""

    @abstractmethod
    def restore_and_focus(self, hwnd: int) -> tuple[bool, str]:
        """Bring target window to foreground and verify focus."""

    @abstractmethod
    def capture_client_area(self, hwnd: int) -> tuple[Image.Image | None, WindowGeometry | None, str]:
        """Capture ONLY the selected window's client area (never full desktop fallback)."""

    @abstractmethod
    def list_ui_elements(self, hwnd: int, max_elements: int = 80) -> list[UIElementInfo]:
        """Enumerate sanitized accessibility/child controls as #N (never password values)."""

    @abstractmethod
    def find_password_field_boxes(self, hwnd: int) -> list[tuple[int, int, int, int]]:
        """Return client-relative pixel boxes (x1,y1,x2,y2) of password fields to blackout."""

    @abstractmethod
    def click_screen(self, x: int, y: int, button: str = "left", double: bool = False) -> tuple[bool, str]:
        """Send a real pointer click at native screen coordinates (Drive mode)."""

    def drag_screen(self, x1: int, y1: int, x2: int, y2: int) -> tuple[bool, str]:
        """Drag left mouse button smoothly between two native screen coordinates (Drive mode)."""
        return False, "Drag not supported by this adapter"

    @abstractmethod
    def type_text_foreground(self, text: str) -> tuple[bool, str]:
        """Send Unicode keyboard text to the foreground focused field (Drive mode)."""

    @abstractmethod
    def scroll_screen(self, x: int, y: int, delta: int) -> tuple[bool, str]:
        """Send a mouse wheel scroll at native screen coordinates."""

    @abstractmethod
    def press_hotkey(self, chord: str) -> tuple[bool, str]:
        """Send a safe key chord such as 'ctrl+t' or 'enter' (instant commands only)."""

    def click_background(self, hwnd: int, client_x: int, client_y: int, element: UIElementInfo | None = None) -> tuple[bool, str]:
        """Click inside target window without moving physical cursor (Background mode)."""
        return False, "Background mode click not supported by this adapter"

    def type_background(self, hwnd: int, text: str, element: UIElementInfo | None = None) -> tuple[bool, str]:
        """Insert text inside target window without moving physical cursor (Background mode)."""
        return False, "Background mode typing not supported by this adapter"

    def scroll_background(self, hwnd: int, client_x: int, client_y: int, delta: int) -> tuple[bool, str]:
        """Scroll inside target window without moving physical cursor (Background mode)."""
        return False, "Background mode scroll not supported by this adapter"

    @abstractmethod
    def release_all_inputs(self) -> None:
        """Release any held modifier keys or mouse buttons immediately."""

    @abstractmethod
    def get_cursor_pos(self) -> tuple[int, int]:
        """Return current physical pointer coordinates in native screen pixels."""

    @abstractmethod
    def open_target(self, target: str) -> tuple[bool, str]:
        """Safely launch an allowlisted app, folder, or https:// URL."""

    @abstractmethod
    def check_permissions(self) -> list[PermissionStatus]:
        """Report native capture, input, and emergency-stop capability status."""

    @abstractmethod
    def start_emergency_monitor(
        self,
        on_emergency_stop: Callable[[str], None],
        on_user_takeover: Callable[[str], None] | None = None,
        pointer_tolerance_px: int = 28,
    ) -> tuple[bool, str]:
        """Start global Double-Esc emergency stop & optional user takeover monitor."""

    @abstractmethod
    def stop_emergency_monitor(self) -> None:
        """Stop the emergency stop monitor thread cleanly."""

    def set_agent_acting(self, acting: bool) -> None:
        """Inform the takeover monitor when the agent itself is dispatching input."""

    def speak_text(self, text: str) -> bool:
        """Optional offline spoken reply (returns False if unsupported)."""
        return False

    def stop_speaking(self) -> None:
        """Stop any ongoing spoken reply."""
