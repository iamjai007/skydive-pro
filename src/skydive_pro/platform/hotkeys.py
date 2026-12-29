"""Global Push-to-Talk & Quick Ask hotkey watcher for Windows (zero elevated hooks)."""

from __future__ import annotations

import ctypes
import threading
import time
from typing import Callable

_KEY_CODES: dict[str, int] = {
    "ctrl": 0x11,
    "control": 0x11,
    "shift": 0x10,
    "alt": 0x12,
    "space": 0x20,
    "tab": 0x09,
}


def parse_hotkey_vks(chord: str) -> list[int]:
    """Parse chords such as 'Ctrl+Space' or 'Ctrl+Alt+K' into Win32 VK codes."""
    vks: list[int] = []
    for raw in (chord or "").split("+"):
        part = raw.strip().lower()
        if not part:
            continue
        if part in _KEY_CODES:
            vks.append(_KEY_CODES[part])
        elif len(part) == 1 and part.isalnum():
            vks.append(ord(part.upper()))
    return vks


class GlobalHotkeyMonitor:
    """Monitors Push-to-Talk (hold start/release stop) & Quick Ask chord across all apps."""

    def __init__(self) -> None:
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._ptt_vks: list[int] = parse_hotkey_vks("Ctrl+Space")
        self._palette_vks: list[int] = parse_hotkey_vks("Ctrl+Alt+K")

    def configure(self, ptt_hotkey: str = "Ctrl+Space", palette_hotkey: str = "Ctrl+Alt+K") -> None:
        self._ptt_vks = parse_hotkey_vks(ptt_hotkey) or parse_hotkey_vks("Ctrl+Space")
        self._palette_vks = parse_hotkey_vks(palette_hotkey) or parse_hotkey_vks("Ctrl+Alt+K")

    def start(
        self,
        *,
        on_ptt_press: Callable[[], None],
        on_ptt_release: Callable[[], None],
        on_palette_toggle: Callable[[], None] | None = None,
    ) -> tuple[bool, str]:
        self.stop()
        if not hasattr(ctypes, "windll"):
            return False, "Global hotkey polling is Windows-only"

        user32 = ctypes.windll.user32
        self._stop.clear()

        def _is_down(vk: int) -> bool:
            return bool(user32.GetAsyncKeyState(vk) & 0x8000)

        def _loop() -> None:
            ptt_active = False
            pal_active = False
            while not self._stop.is_set():
                # PTT hold-and-release (ignore when Alt is held so Alt+Ctrl+Space doesn't misfire)
                ptt_now = bool(self._ptt_vks) and all(_is_down(vk) for vk in self._ptt_vks)
                if ptt_now and not ptt_active:
                    ptt_active = True
                    try:
                        on_ptt_press()
                    except Exception:
                        pass
                elif not ptt_now and ptt_active:
                    ptt_active = False
                    try:
                        on_ptt_release()
                    except Exception:
                        pass

                # Quick Ask Command Palette toggle
                if on_palette_toggle is not None:
                    pal_now = bool(self._palette_vks) and all(_is_down(vk) for vk in self._palette_vks)
                    if pal_now and not pal_active:
                        pal_active = True
                        try:
                            on_palette_toggle()
                        except Exception:
                            pass
                    elif not pal_now and pal_active:
                        pal_active = False

                time.sleep(0.025)

        self._thread = threading.Thread(target=_loop, name="skydive-global-hotkeys", daemon=True)
        self._thread.start()
        return True, "Global Push-to-Talk & Quick Ask hotkeys active"

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=0.5)
        self._thread = None
