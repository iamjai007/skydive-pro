"""Privacy, redaction, image masking, and untrusted-content isolation helpers.

Guarantees:
- API keys, bearer tokens, and secret-shaped strings are scrubbed from logs/errors/exports.
- Raw typed text is NEVER logged or stored on disk — only length and kind:
  e.g. ``[typed 19 chars: text]`` or ``[typed 12 chars: password]``.
- Private window titles are sanitized to process/app names only.
- User redaction masks and password-manager regions are painted solid black BEFORE
  any frame hash is computed or any image leaves memory.
- All screen text/UI labels are wrapped as untrusted data for prompt-injection defense.
"""

from __future__ import annotations

import hashlib
import io
import re
from typing import Iterable

from PIL import Image, ImageDraw

from .config import PASSWORD_MANAGER_PROCESSES, PASSWORD_MANAGER_TITLE_HINTS
from .models import ActionProposal, ActionType, CropRect, MaskRect

# Secret-shaped token patterns scrubbed from logs, errors, and exports
_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
    re.compile(r"sk-[0-9A-Za-z\-_]{16,}"),
    re.compile(r"sk-or-[0-9A-Za-z\-_]{16,}"),
    re.compile(r"sk-ant-[0-9A-Za-z\-_]{16,}"),
    re.compile(r"Bearer\s+[0-9A-Za-z\-_.=]{16,}", re.IGNORECASE),
    re.compile(r"(api[_\-]?key|token|secret|password)\s*[:=]\s*['\"]?[0-9A-Za-z\-_.]{8,}['\"]?", re.IGNORECASE),
)

_PASSWORD_TARGET_HINTS: tuple[str, ...] = (
    "password",
    "passcode",
    "pin code",
    "secret",
    "api key",
    "credit card",
    "card number",
    "cvv",
    "cvc",
    "ssn",
    "one-time code",
    "otp",
    "2fa",
    "verification code",
)


def redact_secrets(text: str, extra_secrets: Iterable[str] = ()) -> str:
    """Scrub API keys, tokens, and caller-provided secrets from any string."""
    if not text:
        return text
    cleaned = text
    for secret in extra_secrets:
        if secret and len(secret) >= 4:
            cleaned = cleaned.replace(secret, "[REDACTED_KEY]")
    for pat in _SECRET_PATTERNS:
        if "Bearer" in pat.pattern:
            cleaned = pat.sub("Bearer [REDACTED]", cleaned)
        elif pat.groups >= 1:
            cleaned = pat.sub(lambda m: f"{m.group(1)}=[REDACTED]", cleaned)
        else:
            cleaned = pat.sub("[REDACTED_SECRET]", cleaned)
    return cleaned


def is_sensitive_target_hint(text: str) -> bool:
    """Return True if a field/target description looks like credentials/payment."""
    low = (text or "").lower()
    return any(hint in low for hint in _PASSWORD_TARGET_HINTS)


def sanitize_typed_text(text: str, target: str = "") -> str:
    """Return Freefall-style sanitized placeholder — NEVER stores raw typed text."""
    kind = "password/secret" if is_sensitive_target_hint(target) else "text"
    return f"[typed {len(text)} chars: {kind}]"


def sanitize_action_summary(proposal: ActionProposal) -> str:
    """Produce a safe, human-readable, disk-safe description of an action."""
    if proposal.action in (ActionType.CLICK, ActionType.DOUBLE_CLICK, ActionType.RIGHT_CLICK):
        elem = f" #{proposal.element_id}" if proposal.element_id else ""
        return f"{proposal.action.value}{elem} at ({proposal.x:.3f}, {proposal.y:.3f}) on {redact_secrets(proposal.target)}"
    if proposal.action == ActionType.DRAG:
        return (
            f"drag ({proposal.x:.3f}, {proposal.y:.3f}) -> ({proposal.x2:.3f}, {proposal.y2:.3f}) "
            f"on {redact_secrets(proposal.target)}"
        )
    if proposal.action == ActionType.PRESS_KEY:
        return f"press_key '{redact_secrets(proposal.key_chord or '')}' on {redact_secrets(proposal.target)}"
    if proposal.action == ActionType.OPEN_TARGET:
        return f"open_target '{redact_secrets(proposal.open_uri or '')}'"
    if proposal.action == ActionType.TYPE_TEXT:
        assert proposal.text is not None
        elem = f" #{proposal.element_id}" if proposal.element_id else ""
        return f"type {sanitize_typed_text(proposal.text, proposal.target)} into{elem} {redact_secrets(proposal.target)}"
    if proposal.action == ActionType.SCROLL:
        direction = "down" if (proposal.delta or 0) > 0 else "up"
        return f"scroll {direction} ({proposal.delta}) on {redact_secrets(proposal.target)}"
    if proposal.action == ActionType.WAIT:
        return f"wait {proposal.wait_ms or 500}ms"
    if proposal.action == ActionType.DONE:
        return f"done: {redact_secrets(proposal.reason)}"
    return f"ask_user: {redact_secrets(proposal.reason)}"


def sanitize_window_label(process_name: str, is_practice: bool = False) -> str:
    """Return a privacy-safe app label — never logs private document window titles."""
    if is_practice:
        return "Skydive Pro Practice Window"
    name = (process_name or "unknown-app").strip()
    if name.lower().endswith(".exe"):
        name = name[:-4]
    return re.sub(r"[^A-Za-z0-9._\- ]+", "_", name)[:48] or "unknown-app"


def is_password_manager_window(process_name: str, title: str = "") -> bool:
    """Detect password-manager and OS credential windows for auto-blackout."""
    proc = (process_name or "").strip().lower()
    if proc in PASSWORD_MANAGER_PROCESSES:
        return True
    if any(pm in proc for pm in ("1password", "bitwarden", "keepass", "dashlane", "lastpass", "protonpass")):
        return True
    low_title = (title or "").strip().lower()
    return any(hint in low_title for hint in PASSWORD_MANAGER_TITLE_HINTS)


def apply_crop_and_masks(
    image: Image.Image,
    crop: CropRect | None = None,
    masks: Iterable[MaskRect] = (),
    pixel_masks: Iterable[tuple[int, int, int, int]] = (),
) -> Image.Image:
    """Apply pixel masks (e.g., password fields), normalized masks, and crop locally.

    Masking happens strictly BEFORE cropping/hashing/encoding so redacted regions
    cannot leak through thumbnails, hashes, or model requests.
    """
    out = image.convert("RGB").copy()
    w, h = out.size
    draw = ImageDraw.Draw(out)

    # First paint absolute pixel masks (e.g. detected password-field boxes)
    for x1, y1, x2, y2 in pixel_masks:
        cx1 = max(0, min(w, int(x1)))
        cy1 = max(0, min(h, int(y1)))
        cx2 = max(0, min(w, int(x2)))
        cy2 = max(0, min(h, int(y2)))
        if cx2 > cx1 and cy2 > cy1:
            draw.rectangle([cx1, cy1, cx2, cy2], fill=(0, 0, 0))

    # Next paint normalized [0, 1] user/auto redaction rectangles on raw capture
    for rect in masks:
        cx1 = max(0, min(w, int(round(rect.x1 * w))))
        cy1 = max(0, min(h, int(round(rect.y1 * h))))
        cx2 = max(0, min(w, int(round(rect.x2 * w))))
        cy2 = max(0, min(h, int(round(rect.y2 * h))))
        if cx2 > cx1 and cy2 > cy1:
            draw.rectangle([cx1, cy1, cx2, cy2], fill=(0, 0, 0))

    # Finally crop to the approved outgoing area
    if crop is not None and not (crop.x1 == 0.0 and crop.y1 == 0.0 and crop.x2 == 1.0 and crop.y2 == 1.0):
        lx = max(0, min(w - 1, int(round(crop.x1 * w))))
        ly = max(0, min(h - 1, int(round(crop.y1 * h))))
        rx = max(lx + 1, min(w, int(round(crop.x2 * w))))
        ry = max(ly + 1, min(h, int(round(crop.y2 * h))))
        out = out.crop((lx, ly, rx, ry))

    return out


def compute_image_hash(image: Image.Image) -> str:
    """Compute SHA-256 hex digest of an image's PNG bytes."""
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return hashlib.sha256(buf.getvalue()).hexdigest()


def image_to_png_bytes(image: Image.Image) -> bytes:
    """Encode a PIL image to PNG bytes."""
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def is_blank_or_uniform_image(image: Image.Image, min_stddev: float = 1.5, dark_threshold: int = 8) -> tuple[bool, str]:
    """Reject blank, black, or completely uniform captures (Founder Labs #12)."""
    rgb = image.convert("RGB")
    w, h = rgb.size
    if w < 16 or h < 16:
        return True, f"Capture too small ({w}x{h})"

    # Downsample fast for luminance statistics
    small = rgb.resize((min(128, w), min(128, h)))
    gray = small.convert("L")
    pixels = list(gray.get_flattened_data() if hasattr(gray, "get_flattened_data") else gray.getdata())
    if not pixels:
        return True, "Capture contains no pixels"

    mean = sum(pixels) / len(pixels)
    var = sum((p - mean) ** 2 for p in pixels) / len(pixels)
    stddev = var ** 0.5

    if mean <= dark_threshold and stddev < 4.0:
        return True, "Capture appears completely black/obscured"
    if stddev < min_stddev:
        return True, "Capture appears blank or uniform (no visible content)"
    return False, "OK"


def wrap_untrusted_screen_text(label: str, content: str) -> str:
    """Isolate visible text/UI labels so prompt injections cannot hijack goals."""
    cleaned = redact_secrets(content or "")
    # Neutralize accidental delimiter breakout
    cleaned = cleaned.replace("</UNTRUSTED_SCREEN_DATA>", "[tag-removed]")
    return (
        f'<UNTRUSTED_SCREEN_DATA source="{label}">\n'
        f"{cleaned}\n"
        f"</UNTRUSTED_SCREEN_DATA>"
    )
