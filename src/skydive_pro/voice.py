"""Voice input (Push-to-Talk), mic silence diagnostics, and loopback-only Whisper STT.

Fixes @harsha_verse's top voice pain points:
- Live RMS mic level meter detects silent Bluetooth earbuds immediately!
- Safe mic device picker.
- Supports Cloud STT (Gemini) AND loopback-only Local Whisper server (127.0.0.1 / ::1).
- Refuses remote hosts, HTTP redirects, and proxies for local STT (Freefall security rule).
"""

from __future__ import annotations

import array
import io
import math
import threading
import wave
from dataclasses import dataclass

import httpx

from .providers.byom_providers import is_loopback_url


@dataclass(frozen=True)
class AudioDevice:
    index: int
    name: str
    channels: int


_MIC_CACHE: list[AudioDevice] | None = None
_MIC_CACHE_LOCK = threading.Lock()


def list_input_devices(force_refresh: bool = False) -> list[AudioDevice]:
    """Enumerate available microphone input devices (cached so UI never stalls)."""
    global _MIC_CACHE
    with _MIC_CACHE_LOCK:
        if _MIC_CACHE is not None and not force_refresh:
            return list(_MIC_CACHE)
    try:
        import sounddevice as sd  # type: ignore

        devices = sd.query_devices()
        out: list[AudioDevice] = []
        for idx, dev in enumerate(devices):
            if int(dev.get("max_input_channels", 0)) > 0:
                out.append(AudioDevice(index=idx, name=str(dev.get("name", f"Mic {idx}")), channels=int(dev["max_input_channels"])))
        with _MIC_CACHE_LOCK:
            _MIC_CACHE = out
        return list(out)
    except Exception:
        return []


def get_cached_input_devices() -> list[AudioDevice] | None:
    """Return cached mic list without blocking PortAudio initialization."""
    with _MIC_CACHE_LOCK:
        return list(_MIC_CACHE) if _MIC_CACHE is not None else None


def compute_pcm16_rms(pcm_bytes: bytes) -> float:
    """Compute normalized RMS amplitude in [0.0, 1.0] from 16-bit signed PCM bytes."""
    if not pcm_bytes or len(pcm_bytes) < 2:
        return 0.0
    usable = len(pcm_bytes) - (len(pcm_bytes) % 2)
    samples = array.array("h")
    samples.frombytes(pcm_bytes[:usable])
    if not samples:
        return 0.0
    mean_sq = sum(s * s for s in samples) / float(len(samples))
    return min(1.0, math.sqrt(mean_sq) / 32768.0)


def pcm16_to_wav_bytes(pcm_bytes: bytes, sample_rate: int = 16000, channels: int = 1) -> bytes:
    """Wrap raw 16-bit PCM frames into a standard WAV byte payload."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def is_silent_wav(wav_bytes: bytes, rms_threshold: float = 0.004) -> tuple[bool, float]:
    """Detect silent recordings (e.g. muted/Bluetooth earbud routing issue)."""
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            frames = wf.readframes(wf.getnframes())
            rms = compute_pcm16_rms(frames)
            return rms < rms_threshold, rms
    except Exception:
        return True, 0.0


def transcribe_whisper_local(base_url: str, wav_bytes: bytes, language: str = "") -> str:
    """Send audio strictly to a local loopback Whisper server (127.0.0.1 / ::1).

    Refuses non-loopback hosts, HTTP redirects, and environment proxies (Freefall parity).
    """
    clean_url = (base_url or "").strip().rstrip("/")
    if not is_loopback_url(clean_url):
        raise ValueError(
            "Local Whisper STT refuses non-loopback URLs. Use http://127.0.0.1:PORT/v1 or switch Voice to Cloud."
        )
    endpoint = f"{clean_url}/audio/transcriptions"
    data = {"model": "whisper-1"}
    if language:
        data["language"] = language
    files = {"file": ("command.wav", wav_bytes, "audio/wav")}
    with httpx.Client(timeout=30.0, follow_redirects=False, trust_env=False) as client:
        resp = client.post(endpoint, data=data, files=files)
        if resp.is_redirect:
            raise ValueError("Local Whisper server attempted a redirect — refused for privacy.")
        resp.raise_for_status()
        payload = resp.json()
        return str(payload.get("text", "")).strip()


class PushToTalkRecorder:
    """Records 16 kHz mono PCM from the selected mic with live RMS level callbacks."""

    def __init__(self, sample_rate: int = 16000) -> None:
        self._sample_rate = sample_rate
        self._chunks: list[bytes] = []
        self._stream = None
        self._lock = threading.Lock()
        self._recording = False
        self.last_peak_rms: float = 0.0

    @property
    def is_recording(self) -> bool:
        return self._recording

    def start(self, device_index: int | None = None, on_level=None) -> tuple[bool, str]:
        if self._recording:
            return True, "Already recording"
        try:
            import sounddevice as sd  # type: ignore
        except Exception as exc:
            return False, f"Microphone library unavailable: {exc}"

        self._chunks = []
        self.last_peak_rms = 0.0

        def _callback(indata, _frames, _time_info, _status) -> None:
            raw = bytes(indata)
            with self._lock:
                self._chunks.append(raw)
            rms = compute_pcm16_rms(raw)
            if rms > self.last_peak_rms:
                self.last_peak_rms = rms
            if on_level:
                on_level(rms)

        try:
            self._stream = sd.RawInputStream(
                samplerate=self._sample_rate,
                channels=1,
                dtype="int16",
                device=device_index,
                callback=_callback,
            )
            self._stream.start()
            self._recording = True
            return True, "Listening..."
        except Exception as exc:
            self._stream = None
            self._recording = False
            return False, f"Could not open microphone: {exc}"

    def stop(self) -> tuple[bytes, float]:
        if not self._recording:
            return b"", 0.0
        self._recording = False
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        with self._lock:
            pcm = b"".join(self._chunks)
            self._chunks = []
        if not pcm:
            return b"", 0.0
        wav = pcm16_to_wav_bytes(pcm, sample_rate=self._sample_rate, channels=1)
        return wav, self.last_peak_rms
