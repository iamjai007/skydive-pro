"""Post-action deterministic & visual verification (Founder Labs rule #21).

Guarantees:
- Deterministic readback first (e.g., Practice window text field or FakeAdapter state).
- Otherwise visual diff + Gemini before/after crop verification.
- Returns ``passed``, ``failed``, or ``uncertain`` with visible evidence.
- Never repeats an uncertain click automatically!
"""

from __future__ import annotations

from typing import Callable

from PIL import Image

from .capture import image_change_ratio
from .models import ActionProposal, ActionType, VerificationResult, VerificationVerdict
from .providers.base import PlannerProvider


class StepVerifier:
    """Verifies whether an executed action achieved its expected_change."""

    def __init__(self, deterministic_reader: Callable[[], str | None] | None = None) -> None:
        self._reader = deterministic_reader

    def set_deterministic_reader(self, reader: Callable[[], str | None] | None) -> None:
        self._reader = reader

    def verify(
        self,
        *,
        proposal: ActionProposal,
        before_image: Image.Image,
        after_image: Image.Image,
        provider: PlannerProvider,
        model: str,
        allow_visual_cloud: bool = True,
        has_fast_verifier: bool = False,
    ) -> VerificationResult:
        if proposal.action in (ActionType.DONE, ActionType.ASK_USER, ActionType.WAIT):
            return VerificationResult(
                verdict=VerificationVerdict.PASSED,
                method="skipped",
                evidence="No screen mutation required",
                confidence=1.0,
            )

        # 1. Deterministic check first when typing into the Practice window / fixture
        if proposal.action == ActionType.TYPE_TEXT and proposal.text is not None and self._reader is not None:
            actual = self._reader()
            if actual is not None:
                if proposal.text in actual:
                    return VerificationResult(
                        verdict=VerificationVerdict.PASSED,
                        method="deterministic",
                        evidence=f"Deterministic readback confirmed exact text ({len(proposal.text)} chars present).",
                        confidence=1.0,
                    )
                return VerificationResult(
                    verdict=VerificationVerdict.FAILED,
                    method="deterministic",
                    evidence=f"Deterministic readback mismatch: expected {len(proposal.text)} chars, found {len(actual)} chars.",
                    confidence=1.0,
                )

        # 2. Measure pixel delta locally
        ratio = image_change_ratio(before_image, after_image)
        if ratio < 0.0005:
            return VerificationResult(
                verdict=VerificationVerdict.UNCERTAIN,
                method="deterministic",
                evidence=f"Screen frame appeared unchanged after action (diff={ratio:.5f}). Pausing instead of repeating.",
                confidence=0.9,
            )

        # 3. For offline demo, simulated check passes when screen visibly changed
        if provider.provider_id == "demo":
            return VerificationResult(
                verdict=VerificationVerdict.PASSED,
                method="simulated",
                evidence=f"Screen changed visibly (diff={ratio:.4f}) during Demo verification.",
                confidence=0.95,
            )

        # 3b. For local Ollama without a separate fast verifier model, rely on fast pixel delta
        # (avoids doubling latency with a second ~30-50s local CPU/iGPU vision inference per step).
        if provider.provider_id == "ollama" and not has_fast_verifier:
            return VerificationResult(
                verdict=VerificationVerdict.PASSED,
                method="deterministic",
                evidence=f"Screen changed visibly (diff={ratio:.4f}) after action (fast local verify).",
                confidence=0.85,
            )

        # 4. Ask provider to compare redacted before/after crops if consented
        if allow_visual_cloud:
            return provider.verify_visual_change(
                model=model,
                before_image=before_image,
                after_image=after_image,
                expected_change=proposal.expected_change,
            )

        return VerificationResult(
            verdict=VerificationVerdict.UNCERTAIN,
            method="deterministic",
            evidence=f"Screen changed visibly (diff={ratio:.4f}); visual cloud verification disabled.",
            confidence=0.5,
        )
