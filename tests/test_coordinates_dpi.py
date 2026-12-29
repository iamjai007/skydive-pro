"""Tests for crop-relative -> native screen coordinate conversion across DPI scales & monitors."""

import pytest

from skydive_pro.capture import crop_relative_to_client_px, crop_relative_to_screen_px
from skydive_pro.models import CropRect, WindowGeometry


@pytest.mark.parametrize(
    "left,top,width,height,dpi_scale",
    [
        (0, 0, 1000, 800, 1.0),
        (100, 50, 1000, 800, 1.25),
        (-1920, 40, 1280, 720, 1.5),  # Negative secondary monitor origin!
        (2560, -120, 800, 600, 2.0),  # Retina / 200% scale!
    ],
)
def test_coordinate_conversion_with_crop_and_monitor_origin(left, top, width, height, dpi_scale):
    geom = WindowGeometry(
        hwnd=1,
        title="Test",
        process_name="test.exe",
        pid=10,
        client_left=left,
        client_top=top,
        client_width=width,
        client_height=height,
        dpi_scale=dpi_scale,
    )
    crop = CropRect(x1=0.25, y1=0.25, x2=0.75, y2=0.75)

    # Center (0.5, 0.5) of centered crop MUST map to exact center of window
    cx, cy = crop_relative_to_client_px(0.5, 0.5, crop, width, height)
    assert cx == width // 2
    assert cy == height // 2

    sx, sy = crop_relative_to_screen_px(0.5, 0.5, crop, geom)
    assert sx == left + width // 2
    assert sy == top + height // 2


def test_backing_store_scaling_mismatch():
    geom = WindowGeometry(
        hwnd=1,
        title="Retina",
        process_name="app",
        pid=1,
        client_left=100,
        client_top=200,
        client_width=500,
        client_height=400,
        dpi_scale=2.0,
    )
    crop = CropRect()
    # Suppose captured image is 1000x800 (2x Retina backing store)
    sx, sy = crop_relative_to_screen_px(0.5, 0.5, crop, geom, logical_image_size=(1000, 800))
    assert (sx, sy) == (350, 400)
