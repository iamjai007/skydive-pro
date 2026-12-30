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
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import wave
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

from .providers.byom_providers import is_loopback_url


@dataclass(frozen=True)
class AudioDevice:
    index: int
    name: str
    channels: int


_MIC_CACHE: list[AudioDevice] | None = None
_MIC_CACHE_LOCK = threading.Lock()


def _is_usable_input_device(dev: dict, hostapi_name: str) -> bool:
    """Filter out broken WDM-KS / loopback / Bluetooth A2DP sink pseudo-devices on Windows."""
    if int(dev.get("max_input_channels", 0)) <= 0:
        return False
    low_api = (hostapi_name or "").lower()
    if "wdm-ks" in low_api:
        return False
    low_name = str(dev.get("name", "")).lower()
    if any(skip in low_name for skip in ("pc speaker", "stereo mix", "btha2dp", "sound mapper", "primary sound capture")):
        return False
    return True


def list_input_devices(force_refresh: bool = False) -> list[AudioDevice]:
    """Enumerate clean, usable microphone input devices (cached so UI never stalls)."""
    global _MIC_CACHE
    with _MIC_CACHE_LOCK:
        if _MIC_CACHE is not None and not force_refresh:
            return list(_MIC_CACHE)
    try:
        import sounddevice as sd  # type: ignore

        devices = sd.query_devices()
        hostapis = sd.query_hostapis()
        seen_names: set[str] = set()
        out: list[AudioDevice] = []
        # Prefer MME first, then WASAPI, then DirectSound (most compatible on Windows)
        api_rank = {"mme": 0, "windows wasapi": 1, "windows directsound": 2}
        ranked: list[tuple[int, int, dict]] = []
        for idx, dev in enumerate(devices):
            h_idx = int(dev.get("hostapi", 0))
            h_name = str(hostapis[h_idx]["name"]) if 0 <= h_idx < len(hostapis) else ""
            if _is_usable_input_device(dev, h_name):
                ranked.append((api_rank.get(h_name.lower(), 3), idx, dev))
        ranked.sort(key=lambda item: (item[0], item[1]))
        for _rank, idx, dev in ranked:
            nm = str(dev.get("name", f"Mic {idx}")).strip()
            norm = nm.lower()
            if norm in seen_names:
                continue
            seen_names.add(norm)
            out.append(AudioDevice(index=idx, name=nm, channels=int(dev["max_input_channels"])))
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


def is_whisper_local_reachable(base_url: str, timeout: float = 0.25) -> bool:
    """Fast loopback-only TCP reachability probe for a local Whisper server."""
    clean_url = (base_url or "").strip().rstrip("/")
    if not clean_url or not is_loopback_url(clean_url):
        return False
    try:
        parsed = urlparse(clean_url)
        host = (parsed.hostname or "127.0.0.1").strip()
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def choose_stt_backend(configured: str, *, has_gemini_key: bool, whisper_url: str) -> str:
    """Resolve effective STT backend while honoring explicit user overrides.

    When configured as ``"auto"``:
      1. Gemini Cloud STT if a Gemini API key is saved
      2. Local Whisper server if loopback endpoint is listening
      3. Windows built-in offline SpeechRecognitionEngine (zero keys, zero servers)
    """
    choice = (configured or "auto").strip().lower()
    if choice in ("cloud", "whisper-local", "windows-offline"):
        return choice
    if has_gemini_key:
        return "cloud"
    if is_whisper_local_reachable(whisper_url):
        return "whisper-local"
    if sys.platform == "win32":
        return "windows-offline"
    return "cloud"


def transcribe_windows_offline(wav_bytes: bytes, language: str = "") -> str:
    """Transcribe a WAV clip offline using Windows built-in System.Speech (zero API keys)."""
    if sys.platform != "win32":
        raise RuntimeError("Windows offline speech recognition is only available on Windows.")
    if not wav_bytes:
        return ""
    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            tf.write(wav_bytes)
            tmp_path = tf.name
        env = dict(os.environ)
        env["SKYDIVE_WAV_PATH"] = tmp_path
        env["SKYDIVE_STT_LANG"] = (language or "").strip()
        ps_script = (
            "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
            "Add-Type -AssemblyName System.Speech; "
            "$lang = $env:SKYDIVE_STT_LANG; "
            "$rec = $null; "
            "if ($lang) { "
            "  $match = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() "
            "    | Where-Object { $_.Culture.Name -like ($lang + '*') } | Select-Object -First 1; "
            "  if ($match) { $rec = New-Object System.Speech.Recognition.SpeechRecognitionEngine($match) } "
            "} "
            "if (-not $rec) { $rec = New-Object System.Speech.Recognition.SpeechRecognitionEngine } "
            "$choices = New-Object System.Speech.Recognition.Choices @( "
            "  'minimize everything','minimize all','minimize all windows','minimize all tabs','minimize all tabs that you see', "
            "  'hide all windows','hide everything','show desktop','restore all windows','restore everything','unminimize all', "
            "  'open notepad','open calculator','open paint','open chrome','open edge','open explorer','open settings', "
            "  'open downloads','open documents','open desktop', "
            "  'scroll down','scroll up','again','a little more','next tab','previous tab','new tab', "
            "  'zoom in','zoom out','refresh','reload','undo','press enter' "
            "); "
            "$gb = New-Object System.Speech.Recognition.GrammarBuilder($choices); "
            "$cg = New-Object System.Speech.Recognition.Grammar($gb); $cg.Weight = 1.0; $cg.Priority = 10; "
            "$dg = New-Object System.Speech.Recognition.DictationGrammar; $dg.Weight = 0.5; "
            "$rec.LoadGrammar($cg); $rec.LoadGrammar($dg); "
            "$rec.SetInputToWaveFile($env:SKYDIVE_WAV_PATH); "
            "$parts = New-Object System.Collections.Generic.List[string]; "
            "for ($i = 0; $i -lt 10; $i++) { "
            "  try { $r = $rec.Recognize() } catch { break } "
            "  if (-not $r -or -not $r.Text) { break } "
            "  $parts.Add($r.Text) "
            "} "
            "$rec.Dispose(); "
            "Write-Output ($parts -join ' ')"
        )
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=15.0,
            creationflags=creationflags,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()[:200]
            raise RuntimeError(f"Windows offline speech failed: {err or 'unknown error'}")
        return (proc.stdout or "").strip()
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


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
        self._active_sample_rate = sample_rate
        self._chunks: list[bytes] = []
        self._stream = None
        self._lock = threading.Lock()
        self._recording = False
        self.last_peak_rms: float = 0.0
        self._started_at: float = 0.0
        self._last_speech_at: float = 0.0
        self._heard_speech: bool = False
        self._noise_floor: float = 0.0

    @property
    def is_recording(self) -> bool:
        return self._recording

    def should_auto_stop(self, *, silence_seconds: float = 1.4, max_seconds: float = 10.0) -> bool:
        """Adaptive end-of-speech check so click-to-talk stops automatically after speaking."""
        if not self._recording or self._started_at <= 0.0:
            return False
        now = time.monotonic()
        elapsed = now - self._started_at
        if elapsed >= max_seconds:
            return True
        if self._heard_speech and (now - self._last_speech_at) >= silence_seconds:
            return True
        return False

    def start(self, device_index: int | None = None, on_level=None) -> tuple[bool, str]:
        if self._recording:
            return True, "Already recording"
        try:
            import sounddevice as sd  # type: ignore
        except Exception as exc:
            return False, f"Microphone library unavailable: {exc}"

        self._chunks = []
        self.last_peak_rms = 0.0
        self._started_at = time.monotonic()
        self._last_speech_at = self._started_at
        self._heard_speech = False
        self._noise_floor = 0.0

        def _callback(indata, _frames, _time_info, _status) -> None:
            raw = bytes(indata)
            with self._lock:
                self._chunks.append(raw)
            rms = compute_pcm16_rms(raw)
            if rms > self.last_peak_rms:
                self.last_peak_rms = rms
            now = time.monotonic()
            if (now - self._started_at) < 0.35:
                self._noise_floor = rms if self._noise_floor == 0.0 else min(self._noise_floor, rms)
            else:
                speech_thr = max(0.02, self._noise_floor * 2.2)
                if rms >= speech_thr:
                    self._heard_speech = True
                    self._last_speech_at = now
            if on_level:
                on_level(rms)

        # Build safe fallback candidates: requested device (16k + native SR) -> System Default (16k + native SR)
        candidates: list[tuple[int | None, int]] = [(device_index, self._sample_rate)]
        try:
            if device_index is not None:
                native_sr = int(sd.query_devices(device_index).get("default_samplerate", 0) or 0)
                if native_sr > 0 and native_sr != self._sample_rate:
                    candidates.append((device_index, native_sr))
        except Exception:
            pass
        if device_index is not None:
            candidates.append((None, self._sample_rate))
            try:
                def_in = sd.default.device[0]
                if def_in is not None and def_in >= 0:
                    def_sr = int(sd.query_devices(def_in).get("default_samplerate", 0) or 0)
                    if def_sr > 0 and def_sr != self._sample_rate:
                        candidates.append((None, def_sr))
            except Exception:
                pass

        last_err: Exception | None = None
        for idx, sr in candidates:
            try:
                stream = sd.RawInputStream(
                    samplerate=sr,
                    channels=1,
                    dtype="int16",
                    device=idx,
                    callback=_callback,
                )
                stream.start()
                self._stream = stream
                self._active_sample_rate = sr
                self._recording = True
                if idx != device_index and device_index is not None:
                    return True, f"Listening (fell back to System Default mic at {sr} Hz)"
                return True, f"Listening ({sr} Hz)..."
            except Exception as exc:
                last_err = exc
                continue

        self._stream = None
        self._recording = False
        return False, f"Could not open microphone: {last_err}"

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
        wav = pcm16_to_wav_bytes(pcm, sample_rate=self._active_sample_rate, channels=1)
        return wav, self.last_peak_rms
