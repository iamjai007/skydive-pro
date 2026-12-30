"""Configuration, app paths, defaults, and model catalog for Skydive Pro.

No secrets are ever stored in config files. API keys live strictly in the OS
credential vault (Windows Credential Manager / macOS Keychain) via ``keyring``
or in process memory only when the user opts for memory-only storage.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

APP_NAME = "Skydive Pro"
SERVICE_NAME = "skydive-pro"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_LIVE_MODEL = "gemini-2.5-flash-native-audio-preview-12-2025"

# Safety loop hard caps (Founder Labs rule #21)
MAX_STEPS_PER_RUN = 10
MAX_UNCHANGED_FRAMES = 2
MAX_RUN_DURATION_SECONDS = 120.0
DEFAULT_APPROVAL_TTL_SECONDS = 45.0
DEFAULT_RETENTION_DAYS = 7

# Bounded input limits (Founder Labs rule #14)
MAX_TYPED_TEXT_CHARS = 500
MAX_SCROLL_DELTA = 10
MIN_SCROLL_DELTA = -10
MAX_REASON_CHARS = 240
MAX_TARGET_CHARS = 120
MAX_EXPECTED_CHANGE_CHARS = 240

# Per-app notes limits (Freefall parity)
MAX_APP_NOTES_APPS = 10
MAX_NOTES_PER_APP = 5
MAX_NOTE_CHARS = 300

# Password manager process names & title hints to auto-blackout in frames (Freefall parity)
PASSWORD_MANAGER_PROCESSES: frozenset[str] = frozenset(
    {
        "1password.exe",
        "bitwarden.exe",
        "keepassxc.exe",
        "keepass.exe",
        "dashlane.exe",
        "lastpass.exe",
        "proton pass.exe",
        "protonpass.exe",
        "enpass.exe",
        "roboform.exe",
        "keeper.exe",
        "nordpass.exe",
        "credentialuibroker.exe",
        "1password",
        "bitwarden",
        "keepassxc",
        "keychain access",
        "passwords",
    }
)

PASSWORD_MANAGER_TITLE_HINTS: tuple[str, ...] = (
    "credential manager",
    "windows security",
    "keychain access",
    "1password",
    "bitwarden",
    "keepass",
    "dashlane",
    "lastpass",
    "proton pass",
)

# Model catalog metadata (strict manual choice — zero silent switching)
PROVIDER_CATALOG: dict[str, dict[str, Any]] = {
    "gemini": {
        "label": "Google Gemini (Default)",
        "key_env": "GEMINI_API_KEY",
        "default_model": DEFAULT_GEMINI_MODEL,
        "suggested_models": [
            "gemini-3.5-flash-lite",
            "gemini-3.5-flash",
            "gemini-3.6-flash",
            "gemini-3.7-flash",
            "gemini-3.8-flash",
            "gemini-3.1-flash-lite",
        ],
        "supports_vision": True,
        "supports_stt": True,
        "supports_live": True,
        "local": False,
        "disclosure": "Google Gemini API (generativelanguage.googleapis.com)",
        "free_tier_url": "https://aistudio.google.com/apikey",
        "free_tier_note": "Free tier available ($0, no card). Google AI Pro includes ~$10/mo claimable credits at aistudio.google.com.",
    },
    "demo": {
        "label": "Offline Demo (Scripted, No Key)",
        "key_env": "",
        "default_model": "demo-scripted-v1",
        "suggested_models": ["demo-scripted-v1"],
        "supports_vision": True,
        "supports_stt": False,
        "supports_live": False,
        "local": True,
        "disclosure": "Local offline simulator — nothing leaves your computer",
        "free_tier_url": "",
        "free_tier_note": "Always free & offline — scripted Practice window demo.",
    },
    "openai": {
        "label": "OpenAI (Opt-in BYOM)",
        "key_env": "OPENAI_API_KEY",
        "default_model": "gpt-4.1-mini",
        "suggested_models": ["gpt-4.1-mini", "gpt-4.1", "gpt-4o-mini"],
        "supports_vision": True,
        "supports_stt": True,
        "supports_live": False,
        "local": False,
        "disclosure": "OpenAI API (api.openai.com)",
        "free_tier_url": "https://platform.openai.com/api-keys",
        "free_tier_note": "Requires API credits (ChatGPT subscription is separate).",
    },
    "anthropic": {
        "label": "Anthropic Claude (Opt-in BYOM)",
        "key_env": "ANTHROPIC_API_KEY",
        "default_model": "claude-sonnet-4-20250514",
        "suggested_models": ["claude-sonnet-4-20250514", "claude-3-5-haiku-latest"],
        "supports_vision": True,
        "supports_stt": False,
        "supports_live": False,
        "local": False,
        "disclosure": "Anthropic API (api.anthropic.com)",
        "free_tier_url": "https://console.anthropic.com/",
        "free_tier_note": "Requires API credits (Claude subscription is separate).",
    },
    "openrouter": {
        "label": "OpenRouter Free / BYOM (No Card Option)",
        "key_env": "OPENROUTER_API_KEY",
        "default_model": "openrouter/free",
        "suggested_models": [
            "openrouter/free",
            "google/gemini-2.5-flash",
            "openai/gpt-4.1-mini",
            "anthropic/claude-sonnet-4",
        ],
        "supports_vision": True,
        "supports_stt": False,
        "supports_live": False,
        "local": False,
        "disclosure": "OpenRouter API (openrouter.ai) forwarding to selected model vendor",
        "free_tier_url": "https://openrouter.ai/keys",
        "free_tier_note": "Free key (no card): model 'openrouter/free' auto-routes to free vision/JSON models (~20 RPM / ~50 req/day).",
    },
    "ollama": {
        "label": "Ollama / Local Server (Free & Unlimited)",
        "key_env": "OLLAMA_API_KEY",
        "default_model": "qwen2.5vl:3b",
        "suggested_models": ["qwen2.5vl:3b", "gemma3:4b", "qwen2.5vl:7b", "llama3.2-vision:11b", "gemma3:12b"],
        "supports_vision": True,
        "supports_stt": False,
        "supports_live": False,
        "local": True,
        "disclosure": "Local server on loopback (127.0.0.1) — nothing leaves your computer",
        "free_tier_url": "https://ollama.com",
        "free_tier_note": "100% free, unlimited & offline. Leave API key blank and run 'ollama pull qwen2.5vl:3b'.",
    },
}


def get_app_data_dir() -> Path:
    """Return the per-user application data directory (outside the repo)."""
    override = os.environ.get("SKYDIVE_PRO_DATA_DIR")
    if override:
        path = Path(override).expanduser()
    elif sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        path = (Path(base) if base else Path.home() / "AppData" / "Local") / "SkydivePro"
    elif sys.platform == "darwin":
        path = Path.home() / "Library" / "Application Support" / "SkydivePro"
    else:
        xdg = os.environ.get("XDG_DATA_HOME")
        path = (Path(xdg) if xdg else Path.home() / ".local" / "share") / "skydive-pro"
    path.mkdir(parents=True, exist_ok=True)
    return path


class AppSettings(BaseModel):
    """Non-secret user settings stored locally in app data."""

    model_config = ConfigDict(extra="ignore")

    provider: str = "demo"
    model: str = "demo-scripted-v1"
    auto_select_saved_provider: bool = True
    ollama_base_url: str = "http://127.0.0.1:11434/v1"
    default_mode: str = "dry-run"
    allow_drive_mode: bool = False
    safety_profile: str = "strict"  # "strict" (hard-blocks sensitive) | "power_user" (explicit high-risk confirm)
    auto_follow_opened_windows: bool = True
    save_images_opt_in: bool = False
    hide_password_managers: bool = True
    retention_days: int = Field(default=DEFAULT_RETENTION_DAYS, ge=1, le=90)
    max_steps: int = Field(default=MAX_STEPS_PER_RUN, ge=1, le=25)
    max_unchanged_frames: int = Field(default=MAX_UNCHANGED_FRAMES, ge=1, le=5)
    max_duration_seconds: float = Field(default=MAX_RUN_DURATION_SECONDS, ge=15.0, le=600.0)
    approval_ttl_seconds: float = Field(default=DEFAULT_APPROVAL_TTL_SECONDS, ge=10.0, le=300.0)
    stt_backend: str = "auto"  # "auto" | "cloud" | "whisper-local" | "windows-offline"
    whisper_local_url: str = "http://127.0.0.1:8178/v1"
    stt_language: str = ""
    speak_replies: bool = False
    ptt_hotkey: str = "Ctrl+Shift+Space"  # Avoids colliding with IDE Ctrl+Space autocomplete!
    global_hotkeys_enabled: bool = True
    mic_device_index: int | None = None
    companion_enabled: bool = True
    show_tutorial_on_startup: bool = True
    simple_ui_mode: bool = True
    require_outgoing_consent: bool = True
    app_notes_enabled: bool = True
    enable_instant_commands: bool = True
    auto_approve_safe_steps: bool = False  # Hands-free: auto-runs ordinary steps (high-risk/sensitive ALWAYS ask)
    auto_run_voice: bool = False  # Immediately run transcribed voice commands without clicking Go
    pointer_takeover_px: int = Field(default=28, ge=10, le=200)
    assistive_pointer_mode: bool = False
    live_model: str = DEFAULT_LIVE_MODEL
    verifier_model: str = ""  # Optional fast model for visual verification (e.g. gemini-3.5-flash-lite)
    palette_hotkey: str = "Ctrl+Alt+K"
    use_uia_tree: bool = True
    watch_interval_ms: int = Field(default=900, ge=300, le=5000)
    tray_enabled: bool = True
    strict_gemini_only: bool = False

    def settings_path(self) -> Path:
        return get_app_data_dir() / "settings.json"


def load_settings(path: Path | None = None) -> AppSettings:
    """Load non-secret settings from disk, falling back to safe defaults."""
    target = path or (get_app_data_dir() / "settings.json")
    if not target.exists():
        return AppSettings()
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return AppSettings()
        # Strip any accidental key fields if someone hand-edited the file
        for forbidden in ("api_key", "key", "secret", "token", "password"):
            raw.pop(forbidden, None)
        return AppSettings.model_validate(raw)
    except Exception:
        return AppSettings()


def save_settings(settings: AppSettings, path: Path | None = None) -> Path:
    """Persist non-secret settings atomically."""
    target = path or settings.settings_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(settings.model_dump_json(indent=2), encoding="utf-8")
    tmp.replace(target)
    return target
