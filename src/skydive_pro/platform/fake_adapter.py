"""Deterministic offline fixture adapter for testing, preview mode, and Demo runs."""

from __future__ import annotations

import time
from typing import Callable

from PIL import Image, ImageDraw, ImageFont

from ..models import PermissionStatus, UIElementInfo, WindowGeometry
from .base import DesktopAdapter


class FakeDesktopAdapter(DesktopAdapter):
    """Simulated practice window with zero OS input side effects."""

    def __init__(self, width: int = 640, height: int = 420, dpi_scale: float = 1.0) -> None:
        self._width = width
        self._height = height
        self._dpi_scale = dpi_scale
        self._hwnd = 990001
        self._pid = 4242
        self._field_text = ""
        self._field_focused = False
        self._saved_count = 0
        self._scroll_offset = 0
        self._elevated = False
        self._foreground = self._hwnd
        self._client_left = 100
        self._client_top = 80
        self._cursor = (240, 200)
        self._events: list[dict] = []
        self._emergency_active = False
        self._on_stop: Callable[[str], None] | None = None
        self._permission_capture_ok = True
        self._permission_input_ok = True
        self._include_password_field = False
        self._blank_capture = False

    @property
    def platform_name(self) -> str:
        return "Offline Fixture Simulator"

    @property
    def field_text(self) -> str:
        return self._field_text

    @property
    def events(self) -> list[dict]:
        return list(self._events)

    def reset(self) -> None:
        self._field_text = ""
        self._field_focused = False
        self._saved_count = 0
        self._scroll_offset = 0
        self._events.clear()

    def set_geometry(
        self,
        *,
        hwnd: int | None = None,
        pid: int | None = None,
        left: int | None = None,
        top: int | None = None,
        width: int | None = None,
        height: int | None = None,
        dpi_scale: float | None = None,
        elevated: bool | None = None,
    ) -> None:
        if hwnd is not None:
            self._hwnd = hwnd
        if pid is not None:
            self._pid = pid
        if left is not None:
            self._client_left = left
        if top is not None:
            self._client_top = top
        if width is not None:
            self._width = width
        if height is not None:
            self._height = height
        if dpi_scale is not None:
            self._dpi_scale = dpi_scale
        if elevated is not None:
            self._elevated = elevated

    def list_windows(self, exclude_pids: set[int] | None = None) -> list[WindowGeometry]:
        if exclude_pids and self._pid in exclude_pids:
            return []
        return [self.get_window_geometry(self._hwnd)]  # type: ignore[list-item]

    def get_window_geometry(self, hwnd: int) -> WindowGeometry | None:
        if hwnd != self._hwnd:
            return None
        return WindowGeometry(
            hwnd=self._hwnd,
            title="Skydive Pro Practice Window (Offline Fixture)",
            process_name="SkydiveProPractice.exe",
            pid=self._pid,
            client_left=self._client_left,
            client_top=self._client_top,
            client_width=self._width,
            client_height=self._height,
            dpi_scale=self._dpi_scale,
            is_elevated=self._elevated,
            is_minimized=False,
            is_visible=True,
            is_password_manager=False,
            is_practice_window=True,
            captured_at=time.time(),
        )

    def get_foreground_window(self) -> int:
        return self._foreground

    def restore_and_focus(self, hwnd: int) -> tuple[bool, str]:
        if hwnd != self._hwnd:
            return False, "Unknown fixture window"
        self._foreground = hwnd
        return True, "Focused fixture window"

    def _render_frame(self) -> Image.Image:
        if self._blank_capture:
            return Image.new("RGB", (self._width, self._height), (0, 0, 0))
        img = Image.new("RGB", (self._width, self._height), (20, 23, 30))
        draw = ImageDraw.Draw(img)
        font = ImageFont.load_default()

        # Header bar
        draw.rectangle([0, 0, self._width, 48], fill=(30, 35, 46))
        draw.text((20, 17), "SKYDIVE PRO  ·  OFFLINE PRACTICE WINDOW", fill=(235, 240, 248), font=font)

        # Label & input box (approx x: 0.06..0.94, y: 0.24..0.38)
        draw.text((40, 74), "Practice field (blank input):", fill=(170, 182, 204), font=font)
        border = (255, 102, 51) if self._field_focused else (78, 90, 114)
        draw.rounded_rectangle([40, 100, self._width - 40, 152], radius=8, fill=(13, 15, 20), outline=border, width=2)
        shown = self._field_text if self._field_text else ""
        if self._field_focused:
            shown += "|"
        draw.text((54, 120), shown, fill=(242, 246, 255), font=font)

        # Save button (local only)
        draw.rounded_rectangle([40, 180, 180, 224], radius=8, fill=(58, 72, 105), outline=(105, 124, 165), width=1)
        draw.text((92, 196), "Save", fill=(255, 255, 255), font=font)

        # Status readout
        draw.text(
            (40, 255),
            f"Saved locally: {self._saved_count}   |   Scroll offset: {self._scroll_offset}",
            fill=(142, 156, 180),
            font=font,
        )

        # Decorative scrollable card lines
        y_base = 295 - (self._scroll_offset * 12)
        for idx in range(6):
            ry = y_base + idx * 24
            if 280 <= ry <= self._height - 20:
                draw.rounded_rectangle([40, ry, self._width - 40, ry + 16], radius=4, fill=(32, 37, 48))

        if self._include_password_field:
            draw.rectangle([40, 350, 280, 390], fill=(240, 240, 240), outline=(220, 60, 60), width=2)
            draw.text((50, 364), "Password: ********", fill=(30, 30, 30), font=font)

        return img

    def capture_client_area(self, hwnd: int) -> tuple[Image.Image | None, WindowGeometry | None, str]:
        if not self._permission_capture_ok:
            return None, None, "Capture permission denied (simulated)"
        geom = self.get_window_geometry(hwnd)
        if geom is None:
            return None, None, "Fixture window not found"
        return self._render_frame(), geom, "Captured offline fixture"

    def list_ui_elements(self, hwnd: int, max_elements: int = 80) -> list[UIElementInfo]:
        if hwnd != self._hwnd:
            return []
        elems = [
            UIElementInfo(
                element_id=1,
                control_type="Edit",
                name="Practice field",
                automation_id="practice_input",
                is_password=False,
                is_enabled=True,
                left=40,
                top=100,
                right=self._width - 40,
                bottom=152,
            ),
            UIElementInfo(
                element_id=2,
                control_type="Button",
                name="Save",
                automation_id="practice_save_button",
                is_password=False,
                is_enabled=True,
                left=40,
                top=180,
                right=180,
                bottom=224,
            ),
        ]
        if self._include_password_field:
            elems.append(
                UIElementInfo(
                    element_id=3,
                    control_type="Edit",
                    name="Password",
                    automation_id="pw_box",
                    is_password=True,
                    is_enabled=True,
                    left=40,
                    top=350,
                    right=280,
                    bottom=390,
                )
            )
        return elems[:max_elements]

    def find_password_field_boxes(self, hwnd: int) -> list[tuple[int, int, int, int]]:
        if self._include_password_field and hwnd == self._hwnd:
            return [(40, 350, 280, 390)]
        return []

    def click_screen(self, x: int, y: int, button: str = "left", double: bool = False) -> tuple[bool, str]:
        if not self._permission_input_ok:
            return False, "Input permission denied (simulated)"
        cx = int((x - self._client_left) / self._dpi_scale)
        cy = int((y - self._client_top) / self._dpi_scale)
        self._events.append({"kind": "click_screen", "x": x, "y": y, "button": button, "double": double})
        self._cursor = (x, y)
        if 40 <= cx <= self._width - 40 and 100 <= cy <= 152:
            self._field_focused = True
            return True, "Clicked fixture practice field"
        if 40 <= cx <= 180 and 180 <= cy <= 224:
            self._saved_count += 1
            return True, "Clicked fixture Save button"
        self._field_focused = False
        return True, f"Clicked fixture at ({cx}, {cy})"

    def drag_screen(self, x1: int, y1: int, x2: int, y2: int) -> tuple[bool, str]:
        if not self._permission_input_ok:
            return False, "Input permission denied (simulated)"
        self._events.append({"kind": "drag_screen", "x1": x1, "y1": y1, "x2": x2, "y2": y2})
        self._cursor = (x2, y2)
        return True, f"Dragged fixture ({x1},{y1}) -> ({x2},{y2})"

    def type_text_foreground(self, text: str) -> tuple[bool, str]:
        if not self._permission_input_ok:
            return False, "Input permission denied (simulated)"
        self._events.append({"kind": "type_text", "length": len(text)})
        if not self._field_focused:
            return False, "No fixture field focused"
        self._field_text += text
        return True, f"Typed {len(text)} chars into fixture field"

    def scroll_screen(self, x: int, y: int, delta: int) -> tuple[bool, str]:
        if not self._permission_input_ok:
            return False, "Input permission denied (simulated)"
        self._events.append({"kind": "scroll", "x": x, "y": y, "delta": delta})
        self._scroll_offset = max(-5, min(10, self._scroll_offset + delta))
        return True, f"Scrolled fixture by {delta}"

    def press_hotkey(self, chord: str) -> tuple[bool, str]:
        if not self._permission_input_ok:
            return False, "Input permission denied (simulated)"
        self._events.append({"kind": "hotkey", "chord": chord})
        return True, f"Simulated hotkey {chord}"

    def click_background(self, hwnd: int, client_x: int, client_y: int, element: UIElementInfo | None = None) -> tuple[bool, str]:
        if not self._permission_input_ok:
            return False, "Input permission denied (simulated)"
        self._events.append({"kind": "click_bg", "x": client_x, "y": client_y})
        if element and element.automation_id == "practice_input":
            self._field_focused = True
            return True, "Focused practice field in background"
        if 40 <= client_x <= self._width - 40 and 100 <= client_y <= 152:
            self._field_focused = True
            return True, "Focused practice field in background"
        if 40 <= client_x <= 180 and 180 <= client_y <= 224:
            self._saved_count += 1
            return True, "Clicked Save in background"
        return True, "Background click dispatched"

    def type_background(self, hwnd: int, text: str, element: UIElementInfo | None = None) -> tuple[bool, str]:
        if not self._permission_input_ok:
            return False, "Input permission denied (simulated)"
        self._events.append({"kind": "type_bg", "length": len(text)})
        self._field_focused = True
        self._field_text += text
        return True, f"Inserted {len(text)} chars in background"

    def scroll_background(self, hwnd: int, client_x: int, client_y: int, delta: int) -> tuple[bool, str]:
        self._scroll_offset = max(-5, min(10, self._scroll_offset + delta))
        self._events.append({"kind": "scroll_bg", "delta": delta})
        return True, f"Scrolled background by {delta}"

    def release_all_inputs(self) -> None:
        self._events.append({"kind": "release_all_inputs"})

    def get_cursor_pos(self) -> tuple[int, int]:
        return self._cursor

    def open_target(self, target: str) -> tuple[bool, str]:
        self._events.append({"kind": "open_target", "target": target})
        return True, f"Simulated opening '{target}'"

    def check_permissions(self) -> list[PermissionStatus]:
        return [
            PermissionStatus(
                key="capture",
                title="Window Capture (Fixture)",
                status="ready" if self._permission_capture_ok else "denied",
                detail="Simulated offline practice canvas active",
                why_needed="Captures only the selected window client area",
            ),
            PermissionStatus(
                key="input",
                title="Input Injection (Fixture)",
                status="ready" if self._permission_input_ok else "denied",
                detail="Simulated in-memory input only (no OS events)",
                why_needed="Runs approved actions against the selected window",
            ),
            PermissionStatus(
                key="emergency_stop",
                title="Emergency Stop",
                status="ready",
                detail="In-process Stop + Double-Esc simulated hook active",
                why_needed="Immediately halts runs and releases held inputs",
            ),
        ]

    def start_emergency_monitor(
        self,
        on_emergency_stop: Callable[[str], None],
        on_user_takeover: Callable[[str], None] | None = None,
        pointer_tolerance_px: int = 28,
    ) -> tuple[bool, str]:
        self._on_stop = on_emergency_stop
        self._emergency_active = True
        return True, "Simulated emergency stop active"

    def trigger_simulated_stop(self, reason: str = "Double-Esc pressed") -> None:
        if self._on_stop:
            self._on_stop(reason)

    def stop_emergency_monitor(self) -> None:
        self._emergency_active = False
        self._on_stop = None
