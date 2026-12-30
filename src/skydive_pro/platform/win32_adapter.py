"""Native Windows adapter using Win32 APIs at normal user privileges.

Capabilities (Founder Labs #18 + Freefall Windows parity):
- Enumerates visible top-level windows with process identity, client geometry,
  per-monitor DPI scaling, and elevation/UAC detection (refuses elevated targets,
  never requests elevation).
- Captures ONLY the selected window's client area via ``PrintWindow`` with
  ``PW_CLIENTONLY | PW_RENDERFULLCONTENT`` (no full-desktop fallback!).
- Detects and auto-blacks-out password manager windows and password-style edit controls.
- Dispatches foreground ``SendInput`` mouse/keyboard/scroll events at normal privilege.
- Supports Background mode via ``PostMessage``/``SendMessage`` on target HWND/child HWND
  so the physical cursor stays untouched.
- Monitors Double-Esc within 1.0s AND mouse/keyboard takeover globally using a
  lightweight polling thread (``GetAsyncKeyState`` + ``GetCursorPos``) that requires
  zero elevated hooks and works reliably across normal apps.
- Releases all held modifier keys & mouse buttons on Stop or error.
- Supports optional offline spoken replies via Windows SAPI (PowerShell ``System.Speech``).
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import threading
import time
import webbrowser
from pathlib import Path
from typing import Callable

from PIL import Image

from ..models import PermissionStatus, UIElementInfo, WindowGeometry
from ..privacy import is_password_manager_window
from .base import DesktopAdapter
from .win_uia import WindowsUIAInspector

# Win32 constants
PW_CLIENTONLY = 0x00000001
PW_RENDERFULLCONTENT = 0x00000002
SRCCOPY = 0x00CC0020
DIB_RGB_COLORS = 0
SW_RESTORE = 9

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY = 0x0008
TokenElevation = 20

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_VIRTUALDESK = 0x4000

KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

WHEEL_DELTA = 120
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_CHAR = 0x0102
WM_MOUSEWHEEL = 0x020A
ES_PASSWORD = 0x0020
GWL_STYLE = -16

VK_MAP: dict[str, int] = {
    "ctrl": 0x11,
    "control": 0x11,
    "shift": 0x10,
    "alt": 0x12,
    "win": 0x5B,
    "cmd": 0x11,  # map Mac-style cmd hints safely to Ctrl on Windows
    "enter": 0x0D,
    "return": 0x0D,
    "tab": 0x09,
    "esc": 0x1B,
    "escape": 0x1B,
    "space": 0x20,
    "backspace": 0x08,
    "delete": 0x2E,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "home": 0x24,
    "end": 0x23,
    "pgup": 0x21,
    "pgdn": 0x22,
    "pageup": 0x21,
    "pagedown": 0x22,
    "equal": 0xBB,
    "=": 0xBB,
    "plus": 0xBB,
    "+": 0xBB,
    "minus": 0xBD,
    "-": 0xBD,
}

# Safe allowlisted app launch aliases (never runs arbitrary shells!)
ALLOWLISTED_APPS: dict[str, str] = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "paint": "mspaint.exe",
    "explorer": "explorer.exe",
    "file explorer": "explorer.exe",
    "settings": "ms-settings:",
    "edge": "msedge.exe",
    "chrome": "chrome.exe",
    "downloads": str(Path.home() / "Downloads"),
    "documents": str(Path.home() / "Documents"),
    "desktop": str(Path.home() / "Desktop"),
}


# ctypes structures for SendInput
class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wt.LONG),
        ("dy", wt.LONG),
        ("mouseData", wt.DWORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wt.WORD),
        ("wScan", wt.WORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wt.DWORD),
        ("wParamL", wt.WORD),
        ("wParamH", wt.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("union", _INPUT_UNION)]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wt.DWORD),
        ("biWidth", wt.LONG),
        ("biHeight", wt.LONG),
        ("biPlanes", wt.WORD),
        ("biBitCount", wt.WORD),
        ("biCompression", wt.DWORD),
        ("biSizeImage", wt.DWORD),
        ("biXPelsPerMeter", wt.LONG),
        ("biYPelsPerMeter", wt.LONG),
        ("biClrUsed", wt.DWORD),
        ("biClrImportant", wt.DWORD),
    ]


class _BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", _BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]


class _TOKEN_ELEVATION(ctypes.Structure):
    _fields_ = [("TokenIsElevated", wt.DWORD)]


def _set_dpi_awareness() -> None:
    """Enable per-monitor v2 DPI awareness so Win32 coordinates match pixels 1:1."""
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass


class Win32DesktopAdapter(DesktopAdapter):
    """Real Windows 10/11 native adapter running at standard user integrity."""

    def __init__(self) -> None:
        _set_dpi_awareness()
        self._user32 = ctypes.windll.user32
        self._gdi32 = ctypes.windll.gdi32
        self._kernel32 = ctypes.windll.kernel32
        self._advapi32 = ctypes.windll.advapi32

        self._monitor_thread: threading.Thread | None = None
        self._monitor_stop = threading.Event()
        self._agent_acting = threading.Event()
        self._speech_proc: subprocess.Popen | None = None
        self._held_vks: set[int] = set()
        self._held_lock = threading.Lock()
        self._current_pid = os.getpid()
        self._uia = WindowsUIAInspector(cache_ttl_s=1.5, timeout_s=2.0)
        self._configure_win32_signatures()

    def _configure_win32_signatures(self) -> None:
        """Declare exact 64-bit-safe ctypes signatures to prevent handle truncation."""
        H = wt.HANDLE
        HWND = wt.HWND
        HDC = wt.HDC
        BOOL = wt.BOOL
        DWORD = wt.DWORD

        self._user32.IsWindow.argtypes = [HWND]
        self._user32.IsWindow.restype = BOOL
        self._user32.IsWindowVisible.argtypes = [HWND]
        self._user32.IsWindowVisible.restype = BOOL
        self._user32.IsIconic.argtypes = [HWND]
        self._user32.IsIconic.restype = BOOL
        self._user32.GetForegroundWindow.argtypes = []
        self._user32.GetForegroundWindow.restype = HWND
        self._user32.GetWindowDC.argtypes = [HWND]
        self._user32.GetWindowDC.restype = HDC
        self._user32.ReleaseDC.argtypes = [HWND, HDC]
        self._user32.ReleaseDC.restype = ctypes.c_int
        self._user32.PrintWindow.argtypes = [HWND, HDC, wt.UINT]
        self._user32.PrintWindow.restype = BOOL
        self._user32.GetWindowTextLengthW.argtypes = [HWND]
        self._user32.GetWindowTextLengthW.restype = ctypes.c_int
        self._user32.GetWindowTextW.argtypes = [HWND, wt.LPWSTR, ctypes.c_int]
        self._user32.GetWindowTextW.restype = ctypes.c_int
        self._user32.GetClientRect.argtypes = [HWND, ctypes.POINTER(wt.RECT)]
        self._user32.GetClientRect.restype = BOOL
        self._user32.GetWindowRect.argtypes = [HWND, ctypes.POINTER(wt.RECT)]
        self._user32.GetWindowRect.restype = BOOL
        self._user32.ClientToScreen.argtypes = [HWND, ctypes.POINTER(wt.POINT)]
        self._user32.ClientToScreen.restype = BOOL
        self._user32.GetWindowThreadProcessId.argtypes = [HWND, ctypes.POINTER(DWORD)]
        self._user32.GetWindowThreadProcessId.restype = DWORD
        self._user32.GetDpiForWindow.argtypes = [HWND]
        self._user32.GetDpiForWindow.restype = wt.UINT
        self._user32.GetWindowLongW.argtypes = [HWND, ctypes.c_int]
        self._user32.GetWindowLongW.restype = wt.LONG
        self._user32.IsWindowEnabled.argtypes = [HWND]
        self._user32.IsWindowEnabled.restype = BOOL
        self._user32.SetForegroundWindow.argtypes = [HWND]
        self._user32.SetForegroundWindow.restype = BOOL
        self._user32.ShowWindow.argtypes = [HWND, ctypes.c_int]
        self._user32.ShowWindow.restype = BOOL
        self._user32.PostMessageW.argtypes = [HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
        self._user32.PostMessageW.restype = BOOL
        self._user32.SendInput.argtypes = [wt.UINT, ctypes.c_void_p, ctypes.c_int]
        self._user32.SendInput.restype = wt.UINT
        self._user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
        self._user32.GetAsyncKeyState.restype = wt.SHORT
        self._user32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
        self._user32.GetCursorPos.restype = BOOL

        self._gdi32.CreateCompatibleDC.argtypes = [HDC]
        self._gdi32.CreateCompatibleDC.restype = HDC
        self._gdi32.CreateCompatibleBitmap.argtypes = [HDC, ctypes.c_int, ctypes.c_int]
        self._gdi32.CreateCompatibleBitmap.restype = wt.HBITMAP
        self._gdi32.SelectObject.argtypes = [HDC, wt.HGDIOBJ]
        self._gdi32.SelectObject.restype = wt.HGDIOBJ
        self._gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
        self._gdi32.DeleteObject.restype = BOOL
        self._gdi32.DeleteDC.argtypes = [HDC]
        self._gdi32.DeleteDC.restype = BOOL
        self._gdi32.GetDIBits.argtypes = [
            HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p, ctypes.POINTER(_BITMAPINFO), wt.UINT
        ]
        self._gdi32.GetDIBits.restype = ctypes.c_int

        self._kernel32.OpenProcess.argtypes = [DWORD, BOOL, DWORD]
        self._kernel32.OpenProcess.restype = H
        self._kernel32.CloseHandle.argtypes = [H]
        self._kernel32.CloseHandle.restype = BOOL
        self._kernel32.QueryFullProcessImageNameW.argtypes = [H, DWORD, wt.LPWSTR, ctypes.POINTER(DWORD)]
        self._kernel32.QueryFullProcessImageNameW.restype = BOOL

        self._advapi32.OpenProcessToken.argtypes = [H, DWORD, ctypes.POINTER(H)]
        self._advapi32.OpenProcessToken.restype = BOOL
        self._advapi32.GetTokenInformation.argtypes = [
            H, ctypes.c_int, ctypes.c_void_p, DWORD, ctypes.POINTER(DWORD)
        ]
        self._advapi32.GetTokenInformation.restype = BOOL

    @property
    def platform_name(self) -> str:
        return "Windows Native (Win32 PrintWindow + SendInput)"

    def _get_process_info(self, pid: int) -> tuple[str, bool]:
        """Return (process_basename, is_elevated) without requesting elevation."""
        proc_name = "unknown.exe"
        is_elevated = False
        if pid <= 0:
            return proc_name, False
        handle = self._kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            # Access denied on a visible window often means higher integrity / elevated
            return proc_name, True
        try:
            buf = ctypes.create_unicode_buffer(512)
            size = wt.DWORD(len(buf))
            if self._kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                proc_name = os.path.basename(buf.value) or proc_name
            token = wt.HANDLE()
            if self._advapi32.OpenProcessToken(handle, TOKEN_QUERY, ctypes.byref(token)):
                try:
                    elev = _TOKEN_ELEVATION()
                    ret_len = wt.DWORD(0)
                    if self._advapi32.GetTokenInformation(
                        token, TokenElevation, ctypes.byref(elev), ctypes.sizeof(elev), ctypes.byref(ret_len)
                    ):
                        is_elevated = bool(elev.TokenIsElevated)
                finally:
                    self._kernel32.CloseHandle(token)
        except Exception:
            pass
        finally:
            self._kernel32.CloseHandle(handle)
        return proc_name, is_elevated

    def _get_dpi_scale(self, hwnd: int) -> float:
        try:
            dpi = self._user32.GetDpiForWindow(hwnd)
            if dpi and dpi > 0:
                return round(dpi / 96.0, 3)
        except Exception:
            pass
        return 1.0

    def get_window_geometry(self, hwnd: int) -> WindowGeometry | None:
        if not hwnd or not self._user32.IsWindow(hwnd):
            return None
        is_visible = bool(self._user32.IsWindowVisible(hwnd))
        is_minimized = bool(self._user32.IsIconic(hwnd))

        length = self._user32.GetWindowTextLengthW(hwnd)
        title_buf = ctypes.create_unicode_buffer(max(1, length + 1))
        self._user32.GetWindowTextW(hwnd, title_buf, length + 1)
        title = title_buf.value or ""

        rect = wt.RECT()
        if not self._user32.GetClientRect(hwnd, ctypes.byref(rect)):
            return None
        w = int(rect.right - rect.left)
        h = int(rect.bottom - rect.top)
        if w <= 0 or h <= 0:
            return None

        origin = wt.POINT(0, 0)
        if not self._user32.ClientToScreen(hwnd, ctypes.byref(origin)):
            return None

        pid = wt.DWORD(0)
        self._user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        proc_name, is_elevated = self._get_process_info(int(pid.value))
        is_practice = "skydive pro practice window" in title.lower()
        is_pm = is_password_manager_window(proc_name, title)

        return WindowGeometry(
            hwnd=int(hwnd),
            title=title,
            process_name=proc_name,
            pid=int(pid.value),
            client_left=int(origin.x),
            client_top=int(origin.y),
            client_width=w,
            client_height=h,
            dpi_scale=self._get_dpi_scale(hwnd),
            is_elevated=is_elevated,
            is_minimized=is_minimized,
            is_visible=is_visible,
            is_password_manager=is_pm,
            is_practice_window=is_practice,
            captured_at=time.time(),
        )

    def list_windows(self, exclude_pids: set[int] | None = None) -> list[WindowGeometry]:
        found: list[WindowGeometry] = []
        WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

        def _enum_cb(hwnd: int, _lparam: int) -> bool:
            if not self._user32.IsWindowVisible(hwnd) or self._user32.IsIconic(hwnd):
                return True
            geom = self.get_window_geometry(hwnd)
            if geom is None:
                return True
            if geom.client_width < 120 or geom.client_height < 80:
                return True
            if not geom.title.strip():
                return True
            if exclude_pids and geom.pid in exclude_pids and not geom.is_practice_window:
                return True
            # Never list our main controller window as a self-target
            if geom.pid == self._current_pid and not geom.is_practice_window:
                return True
            # Skip known shell chrome
            if geom.process_name.lower() in ("textinputhost.exe", "shellexperiencehost.exe", "searchhost.exe"):
                return True
            if geom.title.strip().lower() in ("program manager", "windows input experience"):
                return True
            found.append(geom)
            return True

        self._user32.EnumWindows(WNDENUMPROC(_enum_cb), 0)
        # Put Practice window first for easy onboarding
        found.sort(key=lambda g: (not g.is_practice_window, g.is_elevated, g.process_name.lower(), g.title.lower()))
        return found

    def get_foreground_window(self) -> int:
        return int(self._user32.GetForegroundWindow() or 0)

    def restore_and_focus(self, hwnd: int) -> tuple[bool, str]:
        if not self._user32.IsWindow(hwnd):
            return False, "Target window no longer exists"
        geom = self.get_window_geometry(hwnd)
        if geom and geom.is_elevated:
            return False, "Refused: target window is elevated/UAC protected"
        try:
            if self._user32.IsIconic(hwnd):
                self._user32.ShowWindow(hwnd, SW_RESTORE)
                time.sleep(0.12)
            self._user32.SetForegroundWindow(hwnd)
            # Wait briefly for Windows foreground switch
            for _ in range(10):
                if self.get_foreground_window() == hwnd:
                    return True, "Target window focused"
                time.sleep(0.03)
            # Fallback: tap Alt lightly to release foreground lock only for same-integrity windows
            if self.get_foreground_window() != hwnd:
                return False, "Windows prevented focusing the target window; click it once and retry"
            return True, "Target window focused"
        except Exception as exc:
            return False, f"Focus failed: {type(exc).__name__}"

    def capture_client_area(self, hwnd: int) -> tuple[Image.Image | None, WindowGeometry | None, str]:
        """Capture ONLY the client area using PrintWindow(PW_CLIENTONLY | PW_RENDERFULLCONTENT)."""
        geom = self.get_window_geometry(hwnd)
        if geom is None:
            return None, None, "Selected window no longer exists"
        if geom.is_elevated:
            return None, geom, "Blocked: target window is elevated or UAC-protected"
        if geom.is_minimized or not geom.is_visible:
            return None, geom, "Selected window is minimized or hidden"

        w, h = geom.client_width, geom.client_height
        hwnd_dc = self._user32.GetWindowDC(hwnd)
        if not hwnd_dc:
            return None, geom, "Could not acquire window DC for capture"

        mem_dc = self._gdi32.CreateCompatibleDC(hwnd_dc)
        bitmap = self._gdi32.CreateCompatibleBitmap(hwnd_dc, w, h)
        old_obj = self._gdi32.SelectObject(mem_dc, bitmap)
        try:
            # Prefer PW_CLIENTONLY | PW_RENDERFULLCONTENT for modern Qt/DirectX/Chromium windows
            ok = self._user32.PrintWindow(hwnd, mem_dc, PW_CLIENTONLY | PW_RENDERFULLCONTENT)
            if not ok:
                ok = self._user32.PrintWindow(hwnd, mem_dc, PW_CLIENTONLY)
            if not ok:
                return None, geom, "PrintWindow client capture failed (never falling back to full desktop)"

            bmi = _BITMAPINFO()
            bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
            bmi.bmiHeader.biWidth = w
            bmi.bmiHeader.biHeight = -h  # top-down DIB
            bmi.bmiHeader.biPlanes = 1
            bmi.bmiHeader.biBitCount = 32
            bmi.bmiHeader.biCompression = 0  # BI_RGB

            buf_size = w * h * 4
            buf = ctypes.create_string_buffer(buf_size)
            lines = self._gdi32.GetDIBits(mem_dc, bitmap, 0, h, buf, ctypes.byref(bmi), DIB_RGB_COLORS)
            if lines != h:
                return None, geom, f"GetDIBits returned {lines}/{h} scanlines"

            img = Image.frombuffer("RGB", (w, h), buf.raw, "raw", "BGRX", 0, 1).copy()
            return img, geom, "Captured client area"
        except Exception as exc:
            return None, geom, f"Capture error: {type(exc).__name__}"
        finally:
            self._gdi32.SelectObject(mem_dc, old_obj)
            self._gdi32.DeleteObject(bitmap)
            self._gdi32.DeleteDC(mem_dc)
            self._user32.ReleaseDC(hwnd, hwnd_dc)

    def _enum_child_windows(self, hwnd: int) -> list[tuple[int, str, str, bool, tuple[int, int, int, int]]]:
        """Enumerate direct & nested Win32 child controls (client-relative boxes)."""
        results: list[tuple[int, str, str, bool, tuple[int, int, int, int]]] = []
        parent_geom = self.get_window_geometry(hwnd)
        if not parent_geom:
            return results
        ox, oy = parent_geom.client_left, parent_geom.client_top
        WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

        def _cb(chwnd: int, _lp: int) -> bool:
            if not self._user32.IsWindowVisible(chwnd):
                return True
            cls_buf = ctypes.create_unicode_buffer(128)
            self._user32.GetClassNameW(chwnd, cls_buf, 128)
            cls_name = cls_buf.value or "Control"

            style = self._user32.GetWindowLongW(chwnd, GWL_STYLE)
            is_pw = "edit" in cls_name.lower() and bool(style & ES_PASSWORD)

            # NEVER read window text of password controls!
            text = ""
            if not is_pw:
                tlen = self._user32.GetWindowTextLengthW(chwnd)
                if 0 < tlen <= 120:
                    tbuf = ctypes.create_unicode_buffer(tlen + 1)
                    self._user32.GetWindowTextW(chwnd, tbuf, tlen + 1)
                    text = tbuf.value or ""

            rect = wt.RECT()
            if self._user32.GetWindowRect(chwnd, ctypes.byref(rect)):
                x1, y1 = int(rect.left - ox), int(rect.top - oy)
                x2, y2 = int(rect.right - ox), int(rect.bottom - oy)
                if x2 > x1 and y2 > y1 and x2 > 0 and y2 > 0 and x1 < parent_geom.client_width and y1 < parent_geom.client_height:
                    results.append((int(chwnd), cls_name, text, is_pw, (x1, y1, x2, y2)))
            return True

        self._user32.EnumChildWindows(hwnd, WNDENUMPROC(_cb), 0)
        return results

    def list_ui_elements(self, hwnd: int, max_elements: int = 80) -> list[UIElementInfo]:
        # Prefer modern Windows UI Automation (Qt, WPF, WinUI 3, Chrome, Edge, Electron)
        geom = self.get_window_geometry(hwnd)
        if geom is not None:
            uia_elems = self._uia.list_elements(geom, max_elements=max_elements)
            if uia_elems:
                return uia_elems
        children = self._enum_child_windows(hwnd)
        out: list[UIElementInfo] = []
        for idx, (chwnd, cls_name, text, is_pw, (x1, y1, x2, y2)) in enumerate(children[:max_elements], start=1):
            enabled = bool(self._user32.IsWindowEnabled(chwnd))
            out.append(
                UIElementInfo(
                    element_id=idx,
                    control_type=cls_name,
                    name="" if is_pw else text,
                    automation_id=str(chwnd),
                    is_password=is_pw,
                    is_enabled=enabled,
                    left=x1,
                    top=y1,
                    right=x2,
                    bottom=y2,
                )
            )
        return out

    def find_password_field_boxes(self, hwnd: int) -> list[tuple[int, int, int, int]]:
        boxes: list[tuple[int, int, int, int]] = []
        for _chwnd, _cls, _text, is_pw, bbox in self._enum_child_windows(hwnd):
            if is_pw:
                boxes.append(bbox)
        # Never spawn synchronous UIA subprocess from the main UI thread (prevents self-deadlock!).
        if threading.current_thread() is threading.main_thread():
            return boxes
        geom = self.get_window_geometry(hwnd)
        if geom is not None:
            for el in self._uia.list_elements(geom, max_elements=60):
                if el.is_password:
                    boxes.append((el.left, el.top, el.right, el.bottom))
        return boxes

    def read_non_password_field(self, hwnd: int, target_hint: str = "") -> str | None:
        """Read back a non-password Edit control via UIA for deterministic verification."""
        return self._uia.read_non_password_field(hwnd, target_hint)

    def _screen_to_abs(self, x: int, y: int) -> tuple[int, int]:
        vx = self._user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
        vy = self._user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
        vw = max(1, self._user32.GetSystemMetrics(SM_CXVIRTUALSCREEN) - 1)
        vh = max(1, self._user32.GetSystemMetrics(SM_CYVIRTUALSCREEN) - 1)
        ax = int(round((x - vx) * 65535.0 / vw))
        ay = int(round((y - vy) * 65535.0 / vh))
        return max(0, min(65535, ax)), max(0, min(65535, ay))

    def _send_inputs(self, inputs: list[_INPUT]) -> tuple[bool, str]:
        if not inputs:
            return True, "No input"
        arr = (_INPUT * len(inputs))(*inputs)
        sent = self._user32.SendInput(len(inputs), ctypes.byref(arr), ctypes.sizeof(_INPUT))
        if sent != len(inputs):
            return False, f"SendInput sent {sent}/{len(inputs)} events (target may block input)"
        return True, "Input sent"

    def click_screen(self, x: int, y: int, button: str = "left", double: bool = False) -> tuple[bool, str]:
        self._agent_acting.set()
        try:
            ax, ay = self._screen_to_abs(x, y)
            if button == "right":
                down_flag, up_flag = MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP
            elif button == "middle":
                down_flag, up_flag = MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP
            else:
                down_flag, up_flag = MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP

            move_in = _INPUT(type=INPUT_MOUSE)
            move_in.union.mi = _MOUSEINPUT(dx=ax, dy=ay, mouseData=0, dwFlags=MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK)
            ok, msg = self._send_inputs([move_in])
            if not ok:
                return False, msg
            time.sleep(0.02)

            clicks = 2 if double else 1
            for _ in range(clicks):
                down_in = _INPUT(type=INPUT_MOUSE)
                down_in.union.mi = _MOUSEINPUT(dwFlags=down_flag)
                up_in = _INPUT(type=INPUT_MOUSE)
                up_in.union.mi = _MOUSEINPUT(dwFlags=up_flag)
                ok, msg = self._send_inputs([down_in, up_in])
                if not ok:
                    return False, msg
                if double:
                    time.sleep(0.04)
            return True, f"Clicked ({x}, {y})"
        finally:
            time.sleep(0.05)
            self._agent_acting.clear()

    def drag_screen(self, x1: int, y1: int, x2: int, y2: int) -> tuple[bool, str]:
        self._agent_acting.set()
        try:
            ax1, ay1 = self._screen_to_abs(x1, y1)
            move_in = _INPUT(type=INPUT_MOUSE)
            move_in.union.mi = _MOUSEINPUT(dx=ax1, dy=ay1, dwFlags=MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK)
            dn = _INPUT(type=INPUT_MOUSE)
            dn.union.mi = _MOUSEINPUT(dwFlags=MOUSEEVENTF_LEFTDOWN)
            ok, msg = self._send_inputs([move_in, dn])
            if not ok:
                return False, msg
            steps = 8
            for i in range(1, steps + 1):
                ix = int(round(x1 + (x2 - x1) * (i / steps)))
                iy = int(round(y1 + (y2 - y1) * (i / steps)))
                ax, ay = self._screen_to_abs(ix, iy)
                step_in = _INPUT(type=INPUT_MOUSE)
                step_in.union.mi = _MOUSEINPUT(dx=ax, dy=ay, dwFlags=MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK)
                self._send_inputs([step_in])
                time.sleep(0.015)
            up = _INPUT(type=INPUT_MOUSE)
            up.union.mi = _MOUSEINPUT(dwFlags=MOUSEEVENTF_LEFTUP)
            ok, msg = self._send_inputs([up])
            if not ok:
                return False, msg
            return True, f"Dragged ({x1},{y1}) -> ({x2},{y2})"
        finally:
            self.release_all_inputs()
            time.sleep(0.04)
            self._agent_acting.clear()

    def type_text_foreground(self, text: str) -> tuple[bool, str]:
        self._agent_acting.set()
        try:
            events: list[_INPUT] = []
            for ch in text:
                if ch == "\r":
                    continue
                if ch == "\n":
                    vk = VK_MAP["enter"]
                    dn = _INPUT(type=INPUT_KEYBOARD)
                    dn.union.ki = _KEYBDINPUT(wVk=vk, wScan=0, dwFlags=0)
                    up = _INPUT(type=INPUT_KEYBOARD)
                    up.union.ki = _KEYBDINPUT(wVk=vk, wScan=0, dwFlags=KEYEVENTF_KEYUP)
                    events.extend([dn, up])
                    continue
                code = ord(ch)
                if code > 0xFFFF:
                    # UTF-16 surrogate pair
                    encoded = ch.encode("utf-16-le")
                    units = [int.from_bytes(encoded[i : i + 2], "little") for i in range(0, len(encoded), 2)]
                else:
                    units = [code]
                for u in units:
                    dn = _INPUT(type=INPUT_KEYBOARD)
                    dn.union.ki = _KEYBDINPUT(wVk=0, wScan=u, dwFlags=KEYEVENTF_UNICODE)
                    up = _INPUT(type=INPUT_KEYBOARD)
                    up.union.ki = _KEYBDINPUT(wVk=0, wScan=u, dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)
                    events.extend([dn, up])
            return self._send_inputs(events)
        finally:
            time.sleep(0.05)
            self._agent_acting.clear()

    def scroll_screen(self, x: int, y: int, delta: int) -> tuple[bool, str]:
        self._agent_acting.set()
        try:
            ax, ay = self._screen_to_abs(x, y)
            move_in = _INPUT(type=INPUT_MOUSE)
            move_in.union.mi = _MOUSEINPUT(dx=ax, dy=ay, mouseData=0, dwFlags=MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK)
            wheel_val = -int(delta) * WHEEL_DELTA  # positive proposal delta = scroll down
            wheel_in = _INPUT(type=INPUT_MOUSE)
            wheel_in.union.mi = _MOUSEINPUT(mouseData=wt.DWORD(wheel_val & 0xFFFFFFFF), dwFlags=MOUSEEVENTF_WHEEL)
            return self._send_inputs([move_in, wheel_in])
        finally:
            time.sleep(0.04)
            self._agent_acting.clear()

    def press_hotkey(self, chord: str) -> tuple[bool, str]:
        self._agent_acting.set()
        try:
            parts = [p.strip().lower() for p in chord.split("+") if p.strip()]
            vks: list[int] = []
            for p in parts:
                if p in VK_MAP:
                    vks.append(VK_MAP[p])
                elif len(p) == 1 and p.isalnum():
                    vks.append(ord(p.upper()))
                else:
                    return False, f"Unsupported key '{p}'"
            if not vks:
                return False, "Empty hotkey chord"

            events: list[_INPUT] = []
            with self._held_lock:
                for vk in vks:
                    dn = _INPUT(type=INPUT_KEYBOARD)
                    dn.union.ki = _KEYBDINPUT(wVk=vk, dwFlags=0)
                    events.append(dn)
                    self._held_vks.add(vk)
                for vk in reversed(vks):
                    up = _INPUT(type=INPUT_KEYBOARD)
                    up.union.ki = _KEYBDINPUT(wVk=vk, dwFlags=KEYEVENTF_KEYUP)
                    events.append(up)
            ok, msg = self._send_inputs(events)
            with self._held_lock:
                for vk in vks:
                    self._held_vks.discard(vk)
            return ok, msg
        finally:
            time.sleep(0.04)
            self._agent_acting.clear()

    def _find_child_at(self, hwnd: int, client_x: int, client_y: int) -> tuple[int, int, int]:
        """Resolve deepest child HWND and its local coordinates for Background PostMessage."""
        for chwnd, _cls, _txt, _pw, (x1, y1, x2, y2) in reversed(self._enum_child_windows(hwnd)):
            if x1 <= client_x <= x2 and y1 <= client_y <= y2:
                return chwnd, client_x - x1, client_y - y1
        return hwnd, client_x, client_y

    def click_background(self, hwnd: int, client_x: int, client_y: int, element: UIElementInfo | None = None) -> tuple[bool, str]:
        if not self._user32.IsWindow(hwnd):
            return False, "Target window no longer exists"
        target_hwnd, lx, ly = self._find_child_at(hwnd, client_x, client_y)
        if element and element.automation_id.isdigit():
            cand = int(element.automation_id)
            if self._user32.IsWindow(cand):
                target_hwnd = cand
                lx = max(2, (element.right - element.left) // 2)
                ly = max(2, (element.bottom - element.top) // 2)
        lparam = ((ly & 0xFFFF) << 16) | (lx & 0xFFFF)
        self._user32.PostMessageW(target_hwnd, WM_LBUTTONDOWN, 1, lparam)
        time.sleep(0.02)
        self._user32.PostMessageW(target_hwnd, WM_LBUTTONUP, 0, lparam)
        return True, f"Background click posted to HWND {target_hwnd} (cursor untouched)"

    def type_background(self, hwnd: int, text: str, element: UIElementInfo | None = None) -> tuple[bool, str]:
        if not self._user32.IsWindow(hwnd):
            return False, "Target window no longer exists"
        target_hwnd = hwnd
        if element and element.automation_id.isdigit() and self._user32.IsWindow(int(element.automation_id)):
            target_hwnd = int(element.automation_id)
        for ch in text:
            self._user32.PostMessageW(target_hwnd, WM_CHAR, ord(ch), 0)
        return True, f"Background text posted ({len(text)} chars, cursor untouched)"

    def scroll_background(self, hwnd: int, client_x: int, client_y: int, delta: int) -> tuple[bool, str]:
        if not self._user32.IsWindow(hwnd):
            return False, "Target window no longer exists"
        target_hwnd, _lx, _ly = self._find_child_at(hwnd, client_x, client_y)
        wparam = ((-int(delta) * WHEEL_DELTA) & 0xFFFF) << 16
        lparam = ((client_y & 0xFFFF) << 16) | (client_x & 0xFFFF)
        self._user32.PostMessageW(target_hwnd, WM_MOUSEWHEEL, wparam, lparam)
        return True, f"Background scroll posted ({delta})"

    def release_all_inputs(self, force: bool = False) -> None:
        """Release held modifier keys and mouse buttons defensively (only when acting or forced)."""
        with self._held_lock:
            has_held = bool(self._held_vks)
            extra = list(self._held_vks)
            self._held_vks.clear()
        if not force and not has_held and not self._agent_acting.is_set():
            return
        vks_to_release = [0x10, 0x11, 0x12, 0x5B, 0x5C] + extra
        events: list[_INPUT] = []
        for vk in set(vks_to_release):
            up = _INPUT(type=INPUT_KEYBOARD)
            up.union.ki = _KEYBDINPUT(wVk=vk, dwFlags=KEYEVENTF_KEYUP)
            events.append(up)
        for flag in (MOUSEEVENTF_LEFTUP, MOUSEEVENTF_RIGHTUP, MOUSEEVENTF_MIDDLEUP):
            mu = _INPUT(type=INPUT_MOUSE)
            mu.union.mi = _MOUSEINPUT(dwFlags=flag)
            events.append(mu)
        try:
            self._send_inputs(events)
        except Exception:
            pass

    def get_cursor_pos(self) -> tuple[int, int]:
        pt = wt.POINT()
        self._user32.GetCursorPos(ctypes.byref(pt))
        return int(pt.x), int(pt.y)

    def open_target(self, target: str) -> tuple[bool, str]:
        clean = (target or "").strip()
        low = clean.lower()
        if low.startswith("https://") or low.startswith("http://"):
            webbrowser.open(clean)
            return True, f"Opened URL: {clean}"
        if low in ALLOWLISTED_APPS:
            dest = ALLOWLISTED_APPS[low]
            if dest.startswith("ms-settings:"):
                os.startfile(dest)  # type: ignore[attr-defined]
            else:
                os.startfile(dest)  # type: ignore[attr-defined]
            return True, f"Opened '{clean}'"
        return False, f"Refused unallowlisted target '{clean}' (only safe apps, folders, or https:// URLs allowed)"

    def check_permissions(self) -> list[PermissionStatus]:
        """Inspect Win32 capture, normal-privilege input, and emergency stop readiness."""
        capture_ok = True
        capture_detail = "Win32 PrintWindow (client-only) available at normal user privilege"
        if not hasattr(self._user32, "PrintWindow"):
            capture_ok = False
            capture_detail = "PrintWindow API unavailable"

        is_self_admin = False
        try:
            is_self_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            pass

        input_detail = (
            "SendInput ready at normal user privilege (elevated/UAC targets are blocked)"
            if not is_self_admin
            else "Running elevated — standard-user mode recommended for safety"
        )
        return [
            PermissionStatus(
                key="capture",
                title="Window Client Capture",
                status="ready" if capture_ok else "denied",
                detail=capture_detail,
                why_needed="Captures only the selected window client area (no full desktop fallback).",
                settings_target="ms-settings:privacy-broadfilesystemaccess",
            ),
            PermissionStatus(
                key="input",
                title="Input Control (SendInput)",
                status="limited" if is_self_admin else "ready",
                detail=input_detail,
                why_needed="Executes single-use approved actions inside ordinary windows.",
                settings_target="ms-settings:easeofaccess-mouse",
            ),
            PermissionStatus(
                key="emergency_stop",
                title="Emergency Stop (Double-Esc)",
                status="ready",
                detail="Global Double-Esc (<1.0s) & physical mouse takeover monitor ready",
                why_needed="Cancels pending work, releases held keys, and discards late replies.",
            ),
        ]

    def start_emergency_monitor(
        self,
        on_emergency_stop: Callable[[str], None],
        on_user_takeover: Callable[[str], None] | None = None,
        pointer_tolerance_px: int = 28,
    ) -> tuple[bool, str]:
        self.stop_emergency_monitor()
        self._monitor_stop.clear()

        def _watch() -> None:
            last_esc_down = False
            esc_times: list[float] = []
            last_pos = self.get_cursor_pos()
            while not self._monitor_stop.is_set():
                now = time.monotonic()
                esc_down = bool(self._user32.GetAsyncKeyState(VK_MAP["esc"]) & 0x8000)
                if esc_down and not last_esc_down:
                    esc_times = [t for t in esc_times if now - t <= 1.0]
                    esc_times.append(now)
                    if len(esc_times) >= 2:
                        esc_times.clear()
                        self.release_all_inputs()
                        on_emergency_stop("Emergency stop: Esc pressed twice within 1s")
                last_esc_down = esc_down

                # Detect physical mouse takeover in Drive mode when agent is NOT acting
                cur_pos = self.get_cursor_pos()
                if on_user_takeover is not None and not self._agent_acting.is_set():
                    dx = abs(cur_pos[0] - last_pos[0])
                    dy = abs(cur_pos[1] - last_pos[1])
                    if max(dx, dy) >= pointer_tolerance_px:
                        on_user_takeover("Paused: user moved the mouse")
                last_pos = cur_pos
                time.sleep(0.03)

        try:
            self._monitor_thread = threading.Thread(target=_watch, name="skydive-emergency-stop", daemon=True)
            self._monitor_thread.start()
            return True, "Global Double-Esc emergency monitor running"
        except Exception as exc:
            return False, f"Failed to start emergency monitor: {type(exc).__name__}"

    def stop_emergency_monitor(self) -> None:
        self._monitor_stop.set()
        if self._monitor_thread and self._monitor_thread.is_alive():
            self._monitor_thread.join(timeout=0.5)
        self._monitor_thread = None

    def set_agent_acting(self, acting: bool) -> None:
        if acting:
            self._agent_acting.set()
        else:
            self._agent_acting.clear()

    def speak_text(self, text: str) -> bool:
        """Speak text offline using built-in Windows SAPI (zero API keys, zero network)."""
        clean = (text or "").strip()
        if not clean:
            return False
        self.stop_speaking()
        # Pass text safely via environment variable to avoid PowerShell injection
        env = os.environ.copy()
        env["SKYDIVE_TTS_TEXT"] = clean[:400]
        cmd = [
            "powershell",
            "-NoProfile",
            "-WindowStyle",
            "Hidden",
            "-Command",
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$s.Speak($env:SKYDIVE_TTS_TEXT)",
        ]
        try:
            creation = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self._speech_proc = subprocess.Popen(cmd, env=env, creationflags=creation)
            return True
        except Exception:
            return False

    def stop_speaking(self) -> None:
        proc = self._speech_proc
        self._speech_proc = None
        if proc and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
