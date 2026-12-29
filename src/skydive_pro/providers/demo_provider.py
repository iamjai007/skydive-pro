"""Scripted offline Demo provider (zero API key, zero network, safe Practice flow)."""

from __future__ import annotations

import re

from PIL import Image

from ..config import PROVIDER_CATALOG
from ..models import ActionProposal, ActionType, VerificationResult, VerificationVerdict
from .base import PlannerProvider


class DemoProvider(PlannerProvider):
    """Deterministic scripted planner showcasing the full Observe -> Approve -> Act -> Verify loop."""

    provider_id = "demo"

    def disclosure_text(self) -> str:
        return PROVIDER_CATALOG["demo"]["disclosure"]

    def list_models(self) -> list[str]:
        return ["demo-scripted-v1"]

    def probe_synthetic(self, model: str) -> tuple[bool, str]:
        return True, "Offline Demo simulator ready (no API key, no network traffic)"

    def propose_next_step(
        self,
        *,
        model: str,
        image: Image.Image,
        task: str,
        recent_steps: list[str],
        elements,
        app_notes: list[str],
    ) -> tuple[ActionProposal, float]:
        # Extract desired greeting text if present
        greeting = "Hello, Founder Labs"
        m = re.search(r'(?:type|enter|write)\s+["\']?([^"\'.]+)["\']?', task, re.IGNORECASE)
        if m:
            candidate = m.group(1).strip()
            candidate = re.sub(r"\s+exactly\s+once$", "", candidate, flags=re.IGNORECASE).strip()
            if candidate:
                greeting = candidate

        step_num = len(recent_steps)
        if step_num == 0:
            # Click the Practice field (normalized inside fixture/Practice window)
            fx, fy, eid = 0.45, 0.30, None
            # Prefer real Edit controls first (never match static Text headings like "Practice Window"!)
            w, h = max(1, image.size[0]), max(1, image.size[1])
            chosen = None
            for el in elements:
                ct = el.control_type.lower()
                if ct in ("edit", "document") and not el.is_password:
                    if "practice" in el.name.lower() or "practice" in el.automation_id.lower():
                        chosen = el
                        break
                    if chosen is None:
                        chosen = el
            if chosen is not None:
                cx, cy = chosen.center_px()
                fx = max(0.05, min(0.95, cx / w))
                fy = max(0.05, min(0.95, cy / h))
                eid = chosen.element_id
            return (
                ActionProposal(
                    action=ActionType.CLICK,
                    target="Practice field",
                    x=round(fx, 4),
                    y=round(fy, 4),
                    element_id=eid,
                    expected_change="Practice field is focused with blinking caret",
                    reason="Focus the blank practice field before typing",
                ),
                1.5,
            )

        if step_num == 1:
            return (
                ActionProposal(
                    action=ActionType.TYPE_TEXT,
                    target="Practice field",
                    text=greeting,
                    expected_change="Practice field contains requested text",
                    reason="Enter the requested greeting once without clicking Save",
                ),
                1.5,
            )

        return (
            ActionProposal(
                action=ActionType.DONE,
                target="Practice field",
                expected_change="Requested state is visible",
                reason="Verified requested text appears in the practice field; Save left untouched.",
            ),
            0.8,
        )

    def verify_visual_change(
        self,
        *,
        model: str,
        before_image: Image.Image,
        after_image: Image.Image,
        expected_change: str,
    ) -> VerificationResult:
        return VerificationResult(
            verdict=VerificationVerdict.PASSED,
            method="simulated",
            evidence=f"Offline Demo simulated verification for: {expected_change}",
            confidence=1.0,
        )
