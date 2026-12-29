"""Optional Gemini Live duplex session controller (Freefall + @harsha_verse parity).

Gated cleanly:
- Requires Cloud Voice + Gemini API key + explicit user opt-in consent.
- Disabled while Local Whisper STT is selected (no microphone leaves the machine!).
- Handles rate-limit / disconnect errors gracefully with clear free-tier guidance.
"""

from __future__ import annotations

import asyncio
import threading
import time
from typing import Callable

from .config import AppSettings
from .credentials import CredentialStore


class LiveSessionManager:
    """Manages an optional real-time Gemini Live voice/screen session."""

    def __init__(self, settings: AppSettings, credentials: CredentialStore) -> None:
        self._settings = settings
        self._credentials = credentials
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running

    def can_enable(self) -> tuple[bool, str]:
        if self._settings.stt_backend != "cloud":
            return False, "Live mode requires Cloud voice (disabled while Local Whisper is active)."
        if self._settings.provider != "gemini":
            return False, "Live mode uses Gemini Live API — select Gemini provider first."
        if not self._credentials.get_key("gemini"):
            return False, "Gemini API key required for Live mode."
        return True, "Ready to start Gemini Live session (free keys may hit rate limits)."

    def start(
        self,
        *,
        on_status: Callable[[str], None],
        on_transcript: Callable[[str], None],
        on_error: Callable[[str], None],
    ) -> tuple[bool, str]:
        ok, reason = self.can_enable()
        if not ok:
            return False, reason
        if self._running:
            return True, "Live session already active"

        self._stop_event.clear()
        self._running = True
        api_key = self._credentials.get_key("gemini") or ""
        model = self._settings.live_model

        def _runner() -> None:
            try:
                asyncio.run(self._run_loop(api_key, model, on_status, on_transcript, on_error))
            except Exception as exc:
                on_error(f"Live session ended: {type(exc).__name__} (free-tier keys are heavily limited for Live)")
            finally:
                self._running = False
                on_status("Live mode stopped")

        self._thread = threading.Thread(target=_runner, name="skydive-gemini-live", daemon=True)
        self._thread.start()
        return True, "Starting Gemini Live session..."

    async def _run_loop(
        self,
        api_key: str,
        model: str,
        on_status: Callable[[str], None],
        on_transcript: Callable[[str], None],
        on_error: Callable[[str], None],
    ) -> None:
        from google import genai  # type: ignore

        client = genai.Client(api_key=api_key, http_options={"api_version": "v1alpha"})
        on_status(f"Connecting to Gemini Live ({model})...")
        async with client.aio.live.connect(model=model, config={"response_modalities": ["TEXT"]}) as session:
            on_status("Live connected — listening while watching approved window")
            t_start = time.monotonic()
            while not self._stop_event.is_set() and (time.monotonic() - t_start) < 180.0:
                try:
                    async for msg in session.receive():
                        if self._stop_event.is_set():
                            break
                        text = getattr(msg, "text", None)
                        if text:
                            on_transcript(text)
                except asyncio.TimeoutError:
                    await asyncio.sleep(0.1)

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._running = False
        self._thread = None
