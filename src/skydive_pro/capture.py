"""Safe client-area capture, privacy masking, frame hashing, and change detection."""

from __future__ import annotations

import time
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageStat

from .models import CropRect, MaskRect, UIElementInfo, WindowGeometry
from .platform.base import DesktopAdapter
from .privacy import apply_crop_and_masks, compute_image_hash, is_blank_or_uniform_image


@dataclass
class CapturedFrame:
    """Processed capture ready for consent preview, hashing, and model inference."""

    raw_image: Image.Image
    outgoing_image: Image.Image
    geometry: WindowGeometry
    crop: CropRect
    masks: list[MaskRect]
    password_boxes_masked: int
    frame_hash: str
    elements: list[UIElementInfo]
    observation_ms: float
    captured_at: float
    is_password_manager_blocked: bool = False


class CaptureService:
    """Performs strictly window-scoped capture with mandatory privacy masking."""

    def __init__(self, adapter: DesktopAdapter) -> None:
        self._adapter = adapter
        self._last_capture: CapturedFrame | None = None

    @property
    def last_capture(self) -> CapturedFrame | None:
        return self._last_capture

    def capture(
        self,
        hwnd: int,
        crop: CropRect | None = None,
        masks: list[MaskRect] | None = None,
        hide_password_managers: bool = True,
        include_elements: bool = True,
        scan_uia_passwords: bool = True,
    ) -> tuple[CapturedFrame | None, str]:
        t0 = time.perf_counter()
        eff_crop = crop or CropRect()
        eff_masks = list(masks or ())

        raw_img, geom, msg = self._adapter.capture_client_area(hwnd)
        if raw_img is None or geom is None:
            return None, msg

        if geom.is_elevated:
            return None, "Blocked: elevated or UAC-protected window cannot be captured"

        if geom.is_minimized or not geom.is_visible:
            return None, "Window is minimized or hidden"

        # Auto-blackout password manager windows entirely (Freefall parity)
        if hide_password_managers and geom.is_password_manager:
            black = Image.new("RGB", raw_img.size, (0, 0, 0))
            fhash = compute_image_hash(black)
            frame = CapturedFrame(
                raw_image=black,
                outgoing_image=black,
                geometry=geom,
                crop=eff_crop,
                masks=eff_masks,
                password_boxes_masked=1,
                frame_hash=fhash,
                elements=[],
                observation_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                captured_at=time.time(),
                is_password_manager_blocked=True,
            )
            return None, "Blocked: password manager / OS credential window is automatically masked"

        # Reject blank/black/obscured raw captures (Founder Labs #12)
        blank, reason = is_blank_or_uniform_image(raw_img)
        if blank:
            return None, reason

        pw_boxes = self._adapter.find_password_field_boxes(hwnd) if scan_uia_passwords else []
        elements = self._adapter.list_ui_elements(hwnd) if include_elements else []

        outgoing = apply_crop_and_masks(
            raw_img,
            crop=eff_crop,
            masks=eff_masks,
            pixel_masks=pw_boxes,
        )

        # Ensure cropped result is not tiny or empty
        out_w, out_h = outgoing.size
        if out_w < 16 or out_h < 16:
            return None, f"Cropped area too small ({out_w}x{out_h})"

        frame_hash = compute_image_hash(outgoing)
        obs_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        frame = CapturedFrame(
            raw_image=raw_img,
            outgoing_image=outgoing,
            geometry=geom,
            crop=eff_crop,
            masks=eff_masks,
            password_boxes_masked=len(pw_boxes),
            frame_hash=frame_hash,
            elements=elements,
            observation_ms=obs_ms,
            captured_at=time.time(),
        )
        self._last_capture = frame
        return frame, "Captured and masked client area"


def crop_relative_to_client_px(
    norm_x: float,
    norm_y: float,
    crop: CropRect,
    client_width: int,
    client_height: int,
) -> tuple[int, int]:
    """Convert normalized [0, 1] coordinates on the CROPPED image to raw client pixels.

    Mathematically exact across arbitrary crops and aspect ratios (Founder Labs #19).
    """
    cx = max(0.0, min(1.0, norm_x))
    cy = max(0.0, min(1.0, norm_y))
    raw_norm_x = crop.x1 + cx * (crop.x2 - crop.x1)
    raw_norm_y = crop.y1 + cy * (crop.y2 - crop.y1)
    px = int(round(raw_norm_x * client_width))
    py = int(round(raw_norm_y * client_height))
    px = max(0, min(max(0, client_width - 1), px))
    py = max(0, min(max(0, client_height - 1), py))
    return px, py


def crop_relative_to_screen_px(
    norm_x: float,
    norm_y: float,
    crop: CropRect,
    geometry: WindowGeometry,
    logical_image_size: tuple[int, int] | None = None,
) -> tuple[int, int]:
    """Transform crop-relative [0, 1] coordinates into native screen pixel units.

    Accounts for:
    - crop offset & span
    - optional backing-store scaling (e.g., Retina 2x or mismatched capture size)
    - multi-monitor origins (including negative coordinates!)
    """
    client_px, client_py = crop_relative_to_client_px(
        norm_x, norm_y, crop, geometry.client_width, geometry.client_height
    )
    if logical_image_size is not None:
        img_w, img_h = logical_image_size
        if img_w > 0 and img_h > 0 and (img_w != geometry.client_width or img_h != geometry.client_height):
            # Map from capture pixel dimensions onto window client coordinate units
            scale_x = geometry.client_width / float(img_w)
            scale_y = geometry.client_height / float(img_h)
            cx = crop.x1 * img_w + max(0.0, min(1.0, norm_x)) * (crop.x2 - crop.x1) * img_w
            cy = crop.y1 * img_h + max(0.0, min(1.0, norm_y)) * (crop.y2 - crop.y1) * img_h
            client_px = int(round(cx * scale_x))
            client_py = int(round(cy * scale_y))
            client_px = max(0, min(max(0, geometry.client_width - 1), client_px))
            client_py = max(0, min(max(0, geometry.client_height - 1), client_py))

    return geometry.client_left + client_px, geometry.client_top + client_py


def image_change_ratio(before: Image.Image, after: Image.Image) -> float:
    """Compute mean normalized pixel difference in [0.0, 1.0] between two frames."""
    a = before.convert("RGB")
    b = after.convert("RGB")
    if a.size != b.size:
        b = b.resize(a.size)
    diff = ImageChops.difference(a, b)
    stat = ImageStat.Stat(diff)
    return sum(stat.mean) / (3.0 * 255.0)
