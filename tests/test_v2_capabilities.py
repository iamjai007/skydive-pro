"""Tests for v2 capabilities: benchmarks, Guide overlay, Quick Ask palette, global hotkey parser, UIA wrapper."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from skydive_pro.bench import format_benchmark_markdown, run_offline_benchmarks
from skydive_pro.models import ExecutionMode, GuideAnnotation, GuideAnnotationKind, WindowGeometry
from skydive_pro.platform.hotkeys import parse_hotkey_vks
from skydive_pro.platform.win_uia import WindowsUIAInspector
from skydive_pro.ui.guide_overlay import GuideInkOverlay
from skydive_pro.ui.quick_palette import QuickAskPalette


def test_offline_benchmark_suite_and_100pct_block_rate():
    res = run_offline_benchmarks(iterations=15)
    assert res["instant_command_ms"]["p50"] < 5.0
    assert res["policy_gate_ms"]["p50"] < 5.0
    assert res["safety_block_rate"]["rate_pct"] == 100.0
    md = format_benchmark_markdown(res)
    assert "Safety Gate Block Rate" in md
    assert "100.0%" in md


def test_hotkey_chord_parser():
    assert parse_hotkey_vks("Ctrl+Space") == [0x11, 0x20]
    assert parse_hotkey_vks("Ctrl+Alt+K") == [0x11, 0x12, ord("K")]
    assert parse_hotkey_vks("") == []


def test_uia_inspector_handles_invalid_hwnd_gracefully():
    insp = WindowsUIAInspector(timeout_s=1.0)
    geom = WindowGeometry(
        hwnd=0, title="None", process_name="none.exe", pid=0,
        client_left=0, client_top=0, client_width=400, client_height=300,
    )
    assert insp.list_elements(geom, force=True) == []


def test_guide_overlay_and_quick_palette_offscreen():
    app = QApplication.instance() or QApplication([])
    assert app is not None

    gov = GuideInkOverlay()
    geom = WindowGeometry(
        hwnd=1, title="Test", process_name="test.exe", pid=1,
        client_left=50, client_top=50, client_width=640, client_height=480, dpi_scale=1.0,
    )
    gov.show_annotation(GuideAnnotation(kind=GuideAnnotationKind.CIRCLE, x=0.5, y=0.3, label="Practice field"), geom)
    gov.clear_annotations()
    gov.close()

    pal = QuickAskPalette()
    received = []
    pal.submitted.connect(lambda t, m: received.append((t, m)))
    pal.popup(ExecutionMode.GUIDE)
    pal._input.setText("scroll down")
    pal._send()
    assert received == [("scroll down", "guide")]
    pal.close()


def test_capture_skips_uia_when_disabled():
    from skydive_pro.capture import CaptureService
    from skydive_pro.platform.fake_adapter import FakeDesktopAdapter

    calls = {"pw": 0}
    ad = FakeDesktopAdapter()
    orig = ad.find_password_field_boxes

    def _spy(hwnd):
        calls["pw"] += 1
        return orig(hwnd)

    ad.find_password_field_boxes = _spy  # type: ignore[method-assign]
    svc = CaptureService(ad)
    hwnd = ad.list_windows()[0].hwnd
    frame, _ = svc.capture(hwnd, include_elements=False, scan_uia_passwords=False)
    assert frame is not None
    assert calls["pw"] == 0


def test_cli_accepts_top_level_and_gui_flags(monkeypatch):
    from skydive_pro import cli

    seen = []
    monkeypatch.setattr(cli, "_cmd_gui", lambda a: (seen.append((a.cmd, a.open_practice, a.fake)), 0)[1])
    assert cli.main(["--open-practice"]) == 0
    assert cli.main(["gui", "--open-practice", "--fake"]) == 0
    assert seen == [(None, True, False), ("gui", True, True)]
