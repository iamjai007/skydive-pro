"""Per-app context notes (Freefall parity — never override confirmations or safety)."""

from __future__ import annotations

import json
from pathlib import Path

from .config import MAX_APP_NOTES_APPS, MAX_NOTE_CHARS, MAX_NOTES_PER_APP, get_app_data_dir


class AppNotesStore:
    """Stores short per-app instructions sent only when that app is the active target."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (get_app_data_dir() / "app_notes.json")

    def _load(self) -> dict[str, list[str]]:
        if not self._path.exists():
            return {}
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return {}
            out: dict[str, list[str]] = {}
            for k, v in raw.items():
                if isinstance(k, str) and isinstance(v, list):
                    out[k.strip().lower()] = [str(x)[:MAX_NOTE_CHARS] for x in v[:MAX_NOTES_PER_APP]]
            return out
        except Exception:
            return {}

    def _save(self, data: dict[str, list[str]]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(self._path)

    def list_all(self) -> dict[str, list[str]]:
        return self._load()

    def get_for_app(self, process_name: str) -> list[str]:
        key = (process_name or "").strip().lower().removesuffix(".exe")
        data = self._load()
        return list(data.get(key, []))

    def add_note(self, app_name: str, note: str) -> tuple[bool, str]:
        key = (app_name or "").strip().lower().removesuffix(".exe")
        clean = (note or "").strip()[:MAX_NOTE_CHARS]
        if not key or not clean:
            return False, "App name and note text are required"
        data = self._load()
        if key not in data and len(data) >= MAX_APP_NOTES_APPS:
            return False, f"Maximum of {MAX_APP_NOTES_APPS} apps reached"
        notes = data.setdefault(key, [])
        if len(notes) >= MAX_NOTES_PER_APP:
            return False, f"Maximum of {MAX_NOTES_PER_APP} notes for '{key}' reached"
        notes.append(clean)
        self._save(data)
        return True, f"Added note for '{key}'"

    def remove_app(self, app_name: str) -> None:
        key = (app_name or "").strip().lower().removesuffix(".exe")
        data = self._load()
        if key in data:
            del data[key]
            self._save(data)

    def clear(self) -> None:
        self._save({})
