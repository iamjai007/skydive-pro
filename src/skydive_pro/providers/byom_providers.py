"""Optional Bring-Your-Own-Model (BYOM) thin HTTP adapters (Freefall parity).

Zero extra vendor SDKs: uses ``httpx`` directly for OpenAI, Anthropic, OpenRouter,
and local Ollama/LM Studio/vLLM servers.

IMPORTANT: Never invoked automatically! The user must explicitly pick a provider,
and there is NO silent fallback or provider switching on error.
"""

from __future__ import annotations

import base64
import ipaddress
import json
import time
from urllib.parse import urlparse

import httpx
from PIL import Image

from ..config import PROVIDER_CATALOG
from ..models import ActionProposal, VerificationResult, VerificationVerdict
from ..privacy import image_to_png_bytes, redact_secrets
from .base import (
    SYSTEM_INSTRUCTION,
    PlannerProvider,
    ProviderCallError,
    build_step_prompt,
    parse_strict_action_json,
)


def _b64_png(image: Image.Image) -> str:
    return base64.b64encode(image_to_png_bytes(image)).decode("ascii")


def is_loopback_url(url: str) -> bool:
    """Strictly verify a local endpoint points to literal loopback (127.0.0.1/::1/localhost)."""
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return False
        host = (parsed.hostname or "").strip().lower()
        if host == "localhost":
            return True
        addr = ipaddress.ip_address(host)
        return addr.is_loopback
    except Exception:
        return False


_VISION_MODEL_HINTS: tuple[str, ...] = (
    "qwen2.5vl",
    "qwen2.5-vl",
    "qwen3-vl",
    "qwen3.5",
    "gemma3",
    "llama3.2-vision",
    "llava",
    "minicpm",
    "pixtral",
    "moondream",
    "vision",
)


def is_likely_vision_model(name: str) -> bool:
    low = (name or "").strip().lower()
    return any(hint in low for hint in _VISION_MODEL_HINTS)


def rank_installed_ollama_models(models: list[str]) -> list[str]:
    """Put vision-capable local models first while preserving relative order."""
    vision = [m for m in models if is_likely_vision_model(m)]
    other = [m for m in models if not is_likely_vision_model(m)]
    return vision + other


class OpenAICompatibleProvider(PlannerProvider):
    """Thin httpx adapter for OpenAI, OpenRouter, and local Ollama/LM Studio servers."""

    def __init__(self, provider_id: str, api_key_getter, base_url: str, require_loopback: bool = False) -> None:
        self.provider_id = provider_id
        self._get_key = api_key_getter
        self._base_url = base_url.rstrip("/")
        self._require_loopback = require_loopback

    def disclosure_text(self) -> str:
        meta = PROVIDER_CATALOG.get(self.provider_id, {})
        if self.provider_id == "ollama":
            return f"Local endpoint ({self._base_url}) — nothing leaves your computer"
        return meta.get("disclosure", self._base_url)

    def _headers_and_key(self) -> tuple[dict[str, str], str]:
        if self._require_loopback and not is_loopback_url(self._base_url):
            raise ProviderCallError("network", "Local Ollama endpoint must be a loopback address (127.0.0.1 or ::1).")
        key = self._get_key(self.provider_id) or ""
        if self.provider_id != "ollama" and not key:
            raise ProviderCallError("invalid_key", f"API key missing for provider '{self.provider_id}'.")
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        return headers, key

    def _http_error(self, status: int, body: str, key: str) -> ProviderCallError:
        clean = redact_secrets(body, [key])[:220]
        if status in (401, 403):
            return ProviderCallError("invalid_key", f"Auth failed ({status}): {clean}")
        if status == 429:
            return ProviderCallError("quota", f"Rate limit / quota reached (429): {clean}")
        return ProviderCallError("unavailable", f"HTTP {status}: {clean}")

    def list_models(self) -> list[str]:
        suggested = list(PROVIDER_CATALOG.get(self.provider_id, {}).get("suggested_models", []))
        if self.provider_id != "ollama":
            return suggested
        # Query local Ollama /api/tags strictly over loopback (zero redirects, zero proxies)
        if not is_loopback_url(self._base_url):
            return suggested
        root = self._base_url
        if root.endswith("/v1"):
            root = root[:-3]
        try:
            with httpx.Client(timeout=3.0, follow_redirects=False, trust_env=False) as client:
                resp = client.get(f"{root}/api/tags")
            if resp.status_code == 200:
                models = [str(m.get("name", "")).strip() for m in resp.json().get("models", []) if m.get("name")]
                if models:
                    ordered = rank_installed_ollama_models(models)
                    rest = [s for s in suggested if s not in ordered]
                    return ordered + rest
        except Exception:
            pass
        return suggested

    def probe_synthetic(self, model: str) -> tuple[bool, str]:
        try:
            synth = Image.new("RGB", (64, 64), (20, 40, 80))
            self.propose_next_step(
                model=model,
                image=synth,
                task="Return action done because this is a synthetic connectivity check.",
                recent_steps=[],
                elements=[],
                app_notes=[],
            )
            return True, f"Verified vision + JSON response on {self.provider_id}:{model}"
        except ProviderCallError as exc:
            return False, str(exc)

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
        headers, key = self._headers_and_key()
        prompt = build_step_prompt(task=task, recent_steps=recent_steps, elements=elements, app_notes=app_notes)
        payload = {
            "model": model,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_INSTRUCTION},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{_b64_png(image)}"}},
                    ],
                },
            ],
        }
        if self.provider_id == "ollama":
            payload["reasoning_effort"] = "none"
        timeout = 90.0 if self.provider_id == "ollama" else 45.0
        t0 = time.perf_counter()
        try:
            with httpx.Client(timeout=timeout, follow_redirects=False, trust_env=not self._require_loopback) as client:
                resp = client.post(f"{self._base_url}/chat/completions", headers=headers, json=payload)
                if resp.status_code == 400 and "reasoning_effort" in payload and "reasoning_effort" in resp.text.lower():
                    payload.pop("reasoning_effort", None)
                    resp = client.post(f"{self._base_url}/chat/completions", headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise ProviderCallError("network", redact_secrets(str(exc), [key])[:200]) from exc
        inf_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        if resp.status_code >= 400:
            raise self._http_error(resp.status_code, resp.text, key)
        try:
            content = resp.json()["choices"][0]["message"]["content"]
        except Exception as exc:
            raise ProviderCallError("schema", f"Malformed chat completion response: {exc}") from exc
        return parse_strict_action_json(content), inf_ms

    def verify_visual_change(
        self,
        *,
        model: str,
        before_image: Image.Image,
        after_image: Image.Image,
        expected_change: str,
    ) -> VerificationResult:
        headers, key = self._headers_and_key()
        payload = {
            "model": model,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                "Compare before (image 1) and after (image 2). "
                                f"EXPECTED_CHANGE: {expected_change}. "
                                'Return JSON: {"verdict":"passed|failed|uncertain","evidence":"...","confidence":0.0}'
                            ),
                        },
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{_b64_png(before_image)}"}},
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{_b64_png(after_image)}"}},
                    ],
                }
            ],
        }
        if self.provider_id == "ollama":
            payload["reasoning_effort"] = "none"
        timeout = 90.0 if self.provider_id == "ollama" else 45.0
        try:
            with httpx.Client(timeout=timeout, follow_redirects=False, trust_env=not self._require_loopback) as client:
                resp = client.post(f"{self._base_url}/chat/completions", headers=headers, json=payload)
                if resp.status_code == 400 and "reasoning_effort" in payload and "reasoning_effort" in resp.text.lower():
                    payload.pop("reasoning_effort", None)
                    resp = client.post(f"{self._base_url}/chat/completions", headers=headers, json=payload)
            if resp.status_code >= 400:
                err = self._http_error(resp.status_code, resp.text, key)
                return VerificationResult(verdict=VerificationVerdict.UNCERTAIN, method="visual", evidence=err.message, confidence=0.0)
            data = json.loads(resp.json()["choices"][0]["message"]["content"])
            return VerificationResult(
                verdict=VerificationVerdict(data.get("verdict", "uncertain")),
                method="visual",
                evidence=str(data.get("evidence", "Visual verification finished"))[:400],
                confidence=max(0.0, min(1.0, float(data.get("confidence", 0.5)))),
            )
        except Exception as exc:
            return VerificationResult(
                verdict=VerificationVerdict.UNCERTAIN,
                method="visual",
                evidence=f"Visual verification error: {redact_secrets(str(exc), [key])[:200]}",
                confidence=0.0,
            )


class AnthropicProvider(PlannerProvider):
    """Thin httpx adapter for Anthropic Messages API (opt-in BYOM)."""

    provider_id = "anthropic"

    def __init__(self, api_key_getter) -> None:
        self._get_key = api_key_getter

    def disclosure_text(self) -> str:
        return PROVIDER_CATALOG["anthropic"]["disclosure"]

    def list_models(self) -> list[str]:
        return list(PROVIDER_CATALOG["anthropic"]["suggested_models"])

    def probe_synthetic(self, model: str) -> tuple[bool, str]:
        try:
            synth = Image.new("RGB", (64, 64), (20, 40, 80))
            self.propose_next_step(
                model=model,
                image=synth,
                task="Return action done because this is a synthetic check.",
                recent_steps=[],
                elements=[],
                app_notes=[],
            )
            return True, f"Verified vision + JSON response on anthropic:{model}"
        except ProviderCallError as exc:
            return False, str(exc)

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
        key = self._get_key("anthropic") or ""
        if not key:
            raise ProviderCallError("invalid_key", "Anthropic API key is missing.")
        prompt = build_step_prompt(task=task, recent_steps=recent_steps, elements=elements, app_notes=app_notes)
        payload = {
            "model": model,
            "max_tokens": 512,
            "system": SYSTEM_INSTRUCTION,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": _b64_png(image)}},
                        {"type": "text", "text": prompt},
                    ],
                }
            ],
        }
        headers = {
            "x-api-key": key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        t0 = time.perf_counter()
        try:
            with httpx.Client(timeout=45.0, follow_redirects=False) as client:
                resp = client.post("https://api.anthropic.com/v1/messages", headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise ProviderCallError("network", redact_secrets(str(exc), [key])[:200]) from exc
        inf_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        if resp.status_code in (401, 403):
            raise ProviderCallError("invalid_key", f"Anthropic auth failed ({resp.status_code})")
        if resp.status_code == 429:
            raise ProviderCallError("quota", "Anthropic rate limit / quota reached (429)")
        if resp.status_code >= 400:
            raise ProviderCallError("unavailable", f"Anthropic HTTP {resp.status_code}")
        try:
            blocks = resp.json()["content"]
            text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        except Exception as exc:
            raise ProviderCallError("schema", f"Malformed Anthropic response: {exc}") from exc
        return parse_strict_action_json(text), inf_ms

    def verify_visual_change(
        self,
        *,
        model: str,
        before_image: Image.Image,
        after_image: Image.Image,
        expected_change: str,
    ) -> VerificationResult:
        return VerificationResult(
            verdict=VerificationVerdict.UNCERTAIN,
            method="visual",
            evidence="Use Gemini or deterministic verification for visual diff checks on Anthropic.",
            confidence=0.0,
        )
