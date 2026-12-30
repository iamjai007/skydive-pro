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
            return httpx.Response(
                200,
                json={"models": [{"name": "gpt-oss:20b"}, {"name": "huihui_ai/qwen3.5-abliterated:9b"}, {"name": "qwen2.5vl:3b"}]},
            )

    monkeypatch.setattr(httpx, "Client", FakeClient)
    prov = OpenAICompatibleProvider("ollama", lambda _p: "", "http://127.0.0.1:11434/v1", require_loopback=True)
    models = prov.list_models()
    # Vision-capable models should automatically rank ahead of text-only models!
    assert models[0] == "huihui_ai/qwen3.5-abliterated:9b"
    assert models[1] == "qwen2.5vl:3b"
    assert "gpt-oss:20b" in models
    assert "gemma3:4b" in models


def test_ollama_passes_reasoning_effort_none(monkeypatch):
    from PIL import Image

    seen = {}

    class FakeClient:
        def __init__(self, **kw):
            seen["timeout"] = kw.get("timeout")

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            pass

        def post(self, url, headers=None, json=None):
            seen["url"] = url
            seen["payload"] = json
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": '{"action":"done","target":"screen","expected_change":"none","reason":"ok"}'
                            }
                        }
                    ]
                },
            )

    monkeypatch.setattr(httpx, "Client", FakeClient)
    prov = OpenAICompatibleProvider("ollama", lambda _p: "", "http://127.0.0.1:11434/v1", require_loopback=True)
    prop, _ms = prov.propose_next_step(
        model="huihui_ai/qwen3.5-abliterated:9b",
        image=Image.new("RGB", (32, 32), (10, 20, 30)),
        task="test",
        recent_steps=[],
        elements=[],
        app_notes=[],
    )
    assert prop.action.value == "done"
    assert seen["payload"]["reasoning_effort"] == "none"
    assert seen["timeout"] >= 90.0


def test_ollama_list_models_refuses_non_loopback():
    prov = OpenAICompatibleProvider("ollama", lambda _p: "", "https://remote.example.com/v1", require_loopback=True)
    models = prov.list_models()
    assert models == PROVIDER_CATALOG["ollama"]["suggested_models"]


def test_default_is_zero_key_and_saving_key_auto_switches(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication, QMessageBox

    from skydive_pro.app_notes import AppNotesStore
    from skydive_pro.config import AppSettings
    from skydive_pro.credentials import CredentialStore
    from skydive_pro.ui.settings_tab import SettingsTab

    s = AppSettings()
    assert s.provider == "demo"
    assert s.model == "demo-scripted-v1"
    assert s.auto_select_saved_provider is True

    app = QApplication.instance() or QApplication([])
    assert app is not None
    monkeypatch.setattr(QMessageBox, "information", lambda *_a, **_kw: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr("skydive_pro.ui.settings_tab.save_settings", lambda _st: tmp_path / "settings.json")

    creds = CredentialStore()
    monkeypatch.setattr(creds, "set_key", lambda prov, key, memory_only=False: (True, "Saved in memory"))
    monkeypatch.setattr(creds, "delete_key", lambda _prov: None)

    tab = SettingsTab(settings=s, credentials=creds, notes=AppNotesStore(path=tmp_path / "n.json"))
    # User chooses OpenRouter and saves a key -> automatically becomes active with openrouter/free!
    idx = tab._provider_combo.findData("openrouter")
    tab._provider_combo.setCurrentIndex(idx)
    tab._key_input.setText("sk-or-testdummy1234567890")
    tab._save_key()
    assert s.provider == "openrouter"
    assert s.model == "openrouter/free"

    # Deleting active cloud provider's key cleanly falls back to free Demo
    tab._delete_key()
    assert s.provider == "demo"
    assert s.model == "demo-scripted-v1"
