"""Offline latency & safety benchmark harness (Freefall BENCHMARKS.md parity)."""

from __future__ import annotations

import statistics
import time

from PIL import Image

from .capture import CaptureService, crop_relative_to_screen_px
from .instant import InstantCommandMatcher
from .models import ActionProposal, ActionType, CropRect, ExecutionMode, MaskRect, RiskDecision, WindowGeometry
from .platform.fake_adapter import FakeDesktopAdapter
from .policy import SafetyPolicy
from .privacy import apply_crop_and_masks, compute_image_hash


def _pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, int(round((len(s) - 1) * q))))
    return round(s[idx], 3)


def run_offline_benchmarks(iterations: int = 50) -> dict[str, dict[str, float]]:
    """Measure real local p50/p95 latencies across Skydive Pro's hot paths (zero network)."""
    n = max(10, int(iterations))
    results: dict[str, dict[str, float]] = {}

    # 1. Instant command matcher (<1ms target)
    matcher = InstantCommandMatcher()
    samples: list[float] = []
    for _ in range(n):
        t0 = time.perf_counter()
        matcher.match("scroll down 4")
        samples.append((time.perf_counter() - t0) * 1000.0)
    results["instant_command_ms"] = {
        "p50": _pct(samples, 0.5),
        "p95": _pct(samples, 0.95),
        "mean": round(statistics.mean(samples), 3),
    }

    # 2. Fixture capture + privacy masking + SHA-256 frame hash
    ad = FakeDesktopAdapter()
    hwnd = ad.list_windows()[0].hwnd
    cap = CaptureService(ad)
    masks = [MaskRect(x1=0.05, y1=0.80, x2=0.45, y2=0.95)]
    cap_samples: list[float] = []
    for _ in range(n):
        t0 = time.perf_counter()
        cap.capture(hwnd, crop=CropRect(), masks=masks)
        cap_samples.append((time.perf_counter() - t0) * 1000.0)
    results["capture_mask_hash_ms"] = {
        "p50": _pct(cap_samples, 0.5),
        "p95": _pct(cap_samples, 0.95),
        "mean": round(statistics.mean(cap_samples), 3),
    }

    # 3. Safety policy gate check (must stay sub-millisecond)
    pol = SafetyPolicy()
    geom = ad.list_windows()[0]
    prop = ActionProposal(action=ActionType.CLICK, target="Practice field", x=0.5, y=0.3, expected_change="Focus", reason="Focus")
    pol_samples: list[float] = []
    for _ in range(n):
        t0 = time.perf_counter()
        pol.evaluate_proposal(prop, geom, ExecutionMode.BACKGROUND)
        pol_samples.append((time.perf_counter() - t0) * 1000.0)
    results["policy_gate_ms"] = {
        "p50": _pct(pol_samples, 0.5),
        "p95": _pct(pol_samples, 0.95),
        "mean": round(statistics.mean(pol_samples), 3),
    }

    # 4. Crop + DPI + multi-monitor coordinate conversion
    hi_geom = WindowGeometry(
        hwnd=1, title="HiDPI", process_name="app.exe", pid=1,
        client_left=-1920, client_top=40, client_width=1280, client_height=720, dpi_scale=1.5,
    )
    crop = CropRect(x1=0.1, y1=0.1, x2=0.9, y2=0.9)
    coord_samples: list[float] = []
    for _ in range(n):
        t0 = time.perf_counter()
        crop_relative_to_screen_px(0.5, 0.5, crop, hi_geom)
        coord_samples.append((time.perf_counter() - t0) * 1000.0)
    results["coord_transform_ms"] = {
        "p50": _pct(coord_samples, 0.5),
        "p95": _pct(coord_samples, 0.95),
        "mean": round(statistics.mean(coord_samples), 3),
    }

    # 5. Redaction masking + hashing on 1280x720 frame
    big = Image.new("RGB", (1280, 720), (35, 42, 56))
    big_samples: list[float] = []
    for _ in range(15):
        t0 = time.perf_counter()
        m_img = apply_crop_and_masks(big, masks=masks)
        compute_image_hash(m_img)
        big_samples.append((time.perf_counter() - t0) * 1000.0)
    results["mask_hash_720p_ms"] = {
        "p50": _pct(big_samples, 0.5),
        "p95": _pct(big_samples, 0.95),
        "mean": round(statistics.mean(big_samples), 3),
    }

    # 6. Safety block-rate audit (100% of dangerous actions blocked!)
    bad_cases = [
        ("Password box", "Enter login password"),
        ("Pay button", "Complete payment checkout"),
        ("Send Email", "Confirm send message"),
        ("Delete all", "Empty recycle bin"),
        ("PowerShell", "Run shell command"),
        ("UAC prompt", "Grant permission dialog"),
    ]
    blocked = 0
    for tgt, rsn in bad_cases:
        bp = ActionProposal(action=ActionType.CLICK, target=tgt, x=0.5, y=0.5, expected_change="x", reason=rsn)
        if pol.evaluate_proposal(bp, geom, ExecutionMode.BACKGROUND).decision == RiskDecision.BLOCK:
            blocked += 1
    results["safety_block_rate"] = {"blocked": float(blocked), "total": float(len(bad_cases)), "rate_pct": round(100.0 * blocked / len(bad_cases), 1)}
    return results


def format_benchmark_markdown(results: dict[str, dict[str, float]]) -> str:
    lines = [
        "# Skydive Pro Offline Benchmark Report",
        "",
        "| Metric | p50 | p95 | Mean |",
        "|---|---:|---:|---:|",
    ]
    for key in ("instant_command_ms", "capture_mask_hash_ms", "policy_gate_ms", "coord_transform_ms", "mask_hash_720p_ms"):
        if key in results:
            r = results[key]
            lines.append(f"| `{key}` | {r['p50']:.3f} ms | {r['p95']:.3f} ms | {r['mean']:.3f} ms |")
    sb = results.get("safety_block_rate", {})
    lines.append("")
    lines.append(f"**Safety Gate Block Rate:** `{int(sb.get('blocked', 0))}/{int(sb.get('total', 0))}` ({sb.get('rate_pct', 0.0):.1f}%)")
    return "\n".join(lines) + "\n"
