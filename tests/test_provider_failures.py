"""Offline failure-path tests: invalid keys, quota 429, network errors, no silent switching."""

import httpx
import pytest
from PIL import Image

from skydive_pro.config import AppSettings
from skydive_pro.credentials import CredentialStore
from skydive_pro.providers import ProviderCallError, build_provider
from skydive_pro.providers.byom_providers import OpenAICompatibleProvider
from skydive_pro.providers.gemini_provider import GeminiProvider


def test_gemini_missing_key_raises_without_switching():
    creds = CredentialStore()
    prov = GeminiProvider(lambda _p: None)
    img = Image.new("RGB", (64, 64), (10, 20, 30))
    with pytest.raises(ProviderCallError) as exc:
        prov.propose_next_step(model="gemini-2.5-flash", image=img, task="hi", recent_steps=[], elements=[], app_notes=[])
    assert exc.value.category == "invalid_key"


def test_strict_gemini_only_refuses_other_providers():
    s = AppSettings(provider="openai", strict_gemini_only=True)
    creds = CredentialStore()
    with pytest.raises(ProviderCallError) as exc:
        build_provider(s, creds)
    assert exc.value.category == "unsupported"


def test_classify_invalid_key_quota_and_network():
    prov = GeminiProvider(lambda _p: "AIzaSySecretKey1234567890")
    e1 = prov._classify_error(Exception("401 API_KEY_INVALID AIzaSySecretKey1234567890"), "AIzaSySecretKey1234567890")
    assert e1.category == "invalid_key" and "AIzaSySecretKey1234567890" not in e1.message

    e2 = prov._classify_error(Exception("429 RESOURCE_EXHAUSTED quota exceeded"), "key")
    assert e2.category == "quota"

    e3 = prov._classify_error(Exception("Connection timeout reaching server"), "key")
    assert e3.category == "network"


def test_ollama_refuses_non_loopback_url():
    prov = OpenAICompatibleProvider("ollama", lambda _p: "", "https://evil.example.com/v1", require_loopback=True)
    img = Image.new("RGB", (64, 64), (10, 20, 30))
    with pytest.raises(ProviderCallError) as exc:
        prov.propose_next_step(model="qwen2.5vl:7b", image=img, task="hi", recent_steps=[], elements=[], app_notes=[])
    assert exc.value.category == "network"


def test_openai_compat_handles_429_and_network_failure(monkeypatch):
    class FakeClient:
        def __init__(self, **_kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            pass

        def post(self, *_a, **_kw):
            return httpx.Response(429, text="rate limit hit sk-secret12345678901234")

    monkeypatch.setattr(httpx, "Client", FakeClient)
    prov = OpenAICompatibleProvider("openai", lambda _p: "sk-secret12345678901234", "https://api.openai.com/v1")
    with pytest.raises(ProviderCallError) as exc:
        prov.propose_next_step(
            model="gpt-4.1-mini", image=Image.new("RGB", (64, 64), (1, 2, 3)), task="x", recent_steps=[], elements=[], app_notes=[]
        )
    assert exc.value.category == "quota" and "sk-secret" not in exc.value.message
