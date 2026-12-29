"""Strict manual provider registry — NO silent provider switching allowed."""

from __future__ import annotations

from ..config import AppSettings
from ..credentials import CredentialStore
from .base import PlannerProvider, ProviderCallError
from .byom_providers import AnthropicProvider, OpenAICompatibleProvider
from .demo_provider import DemoProvider
from .gemini_provider import GeminiProvider


def build_provider(settings: AppSettings, credentials: CredentialStore, override_provider: str | None = None) -> PlannerProvider:
    """Instantiate ONLY the user-selected provider. Never substitutes another model."""
    pid = (override_provider or settings.provider or "gemini").strip().lower()

    if settings.strict_gemini_only and pid not in ("gemini", "demo"):
        raise ProviderCallError(
            "unsupported",
            f"Strict Gemini-only mode is enabled. Switch to Gemini or disable Strict Gemini-only mode (refused '{pid}').",
        )

    if pid == "gemini":
        return GeminiProvider(credentials.get_key)
    if pid == "demo":
        return DemoProvider()
    if pid == "openai":
        return OpenAICompatibleProvider("openai", credentials.get_key, "https://api.openai.com/v1")
    if pid == "openrouter":
        return OpenAICompatibleProvider("openrouter", credentials.get_key, "https://openrouter.ai/api/v1")
    if pid == "anthropic":
        return AnthropicProvider(credentials.get_key)
    if pid == "ollama":
        return OpenAICompatibleProvider(
            "ollama", credentials.get_key, settings.ollama_base_url, require_loopback=True
        )
    raise ProviderCallError("unsupported", f"Unknown provider '{pid}'. No automatic fallback permitted.")


__all__ = ["PlannerProvider", "ProviderCallError", "build_provider"]
