"""Tests for integrated zero-cost AI provider defaults (Gemini Free, OpenRouter free, Ollama discovery)."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import httpx

from skydive_pro.config import PROVIDER_CATALOG
from skydive_pro.providers.byom_providers import OpenAICompatibleProvider


def test_provider_catalog_exposes_free_tier_defaults():
    assert PROVIDER_CATALOG["openrouter"]["default_model"] == "openrouter/free"
    assert PROVIDER_CATALOG["openrouter"]["suggested_models"][0] == "openrouter/free"
    assert "aistudio.google.com" in PROVIDER_CATALOG["gemini"]["free_tier_url"]
    assert "openrouter.ai" in PROVIDER_CATALOG["openrouter"]["free_tier_url"]
    assert "ollama.com" in PROVIDER_CATALOG["ollama"]["free_tier_url"]
    for pid, meta in PROVIDER_CATALOG.items():
        assert "free_tier_note" in meta and meta["free_tier_note"], f"Missing free_tier_note on {pid}"
    assert "qwen2.5vl:3b" in PROVIDER_CATALOG["ollama"]["suggested_models"]
    assert "gemma3:4b" in PROVIDER_CATALOG["ollama"]["suggested_models"]


def test_ollama_list_models_discovers_loopback_tags(monkeypatch):
    class FakeClient:
        def __init__(self, **_kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            pass

        def get(self, url):
            assert url == "http://127.0.0.1:11434/api/tags"
            return httpx.Response(200, json={"models": [{"name": "qwen2.5vl:3b"}, {"name": "gpt-oss:20b"}]})

    monkeypatch.setattr(httpx, "Client", FakeClient)
    prov = OpenAICompatibleProvider("ollama", lambda _p: "", "http://127.0.0.1:11434/v1", require_loopback=True)
    models = prov.list_models()
    assert models[0] == "qwen2.5vl:3b"
    assert "gpt-oss:20b" in models
    assert "gemma3:4b" in models


def test_ollama_list_models_refuses_non_loopback():
    prov = OpenAICompatibleProvider("ollama", lambda _p: "", "https://remote.example.com/v1", require_loopback=True)
    models = prov.list_models()
    assert models == PROVIDER_CATALOG["ollama"]["suggested_models"]
