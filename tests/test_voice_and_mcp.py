"""Tests for Voice silence/loopback security and MCP tool routing/bearer auth."""

import io
import sys
import types
import wave

import pytest

from skydive_pro.mcp_server import SkydiveMCPHandler, verify_bearer_auth
from skydive_pro.voice import (
    PushToTalkRecorder,
    _is_usable_input_device,
    choose_stt_backend,
    is_silent_wav,
    pcm16_to_wav_bytes,
    transcribe_whisper_local,
)


def test_choose_stt_backend_auto_order(monkeypatch):
    monkeypatch.setattr("skydive_pro.voice.is_whisper_local_reachable", lambda _u: False)
    assert choose_stt_backend("auto", has_gemini_key=True, whisper_url="http://127.0.0.1:8178/v1") == "cloud"
    assert choose_stt_backend("cloud", has_gemini_key=False, whisper_url="http://127.0.0.1:8178/v1") == "cloud"
    assert choose_stt_backend("windows-offline", has_gemini_key=True, whisper_url="http://127.0.0.1:8178/v1") == "windows-offline"
    monkeypatch.setattr("skydive_pro.voice.is_whisper_local_reachable", lambda _u: True)
    assert choose_stt_backend("auto", has_gemini_key=False, whisper_url="http://127.0.0.1:8178/v1") == "whisper-local"
    monkeypatch.setattr("skydive_pro.voice.is_whisper_local_reachable", lambda _u: False)
    expected = "windows-offline" if sys.platform == "win32" else "cloud"
    assert choose_stt_backend("auto", has_gemini_key=False, whisper_url="http://127.0.0.1:8178/v1") == expected


def test_filters_out_wdmks_and_pseudo_capture_devices():
    assert _is_usable_input_device({"name": "Microphone (Realtek(R) Audio)", "max_input_channels": 2}, "MME") is True
    assert _is_usable_input_device({"name": "Input (btha2dp.sys CMF Buds)", "max_input_channels": 2}, "Windows WDM-KS") is False
    assert _is_usable_input_device({"name": "Stereo Mix (Realtek)", "max_input_channels": 2}, "MME") is False
    assert _is_usable_input_device({"name": "PC Speaker", "max_input_channels": 2}, "MME") is False
    assert _is_usable_input_device({"name": "Microsoft Sound Mapper - Input", "max_input_channels": 2}, "MME") is False


def test_ptt_recorder_falls_back_to_default_and_native_rate(monkeypatch):
    attempts: list[tuple[int | None, int]] = []

    class FakeStream:
        def __init__(self, *, samplerate, channels, dtype, device, callback):
            attempts.append((device, samplerate))
            if device is not None or samplerate != 44100:
                raise RuntimeError(f"cannot open device={device} sr={samplerate}")
            self._callback = callback
            self._started = False

        def start(self):
            self._started = True
            self._callback(b"\x10\x00" * 100, 100, None, None)

        def stop(self):
            self._started = False

        def close(self):
            pass

    fake_sd = types.SimpleNamespace(
        RawInputStream=FakeStream,
        default=types.SimpleNamespace(device=(1, 3)),
        query_devices=lambda idx: {"default_samplerate": 48000 if idx == 24 else 44100},
    )
    monkeypatch.setitem(sys.modules, "sounddevice", fake_sd)

    rec = PushToTalkRecorder(sample_rate=16000)
    ok, msg = rec.start(device_index=24)
    assert ok is True
    assert "System Default" in msg
    assert "44100 Hz" in msg
    assert attempts == [(24, 16000), (24, 48000), (None, 16000), (None, 44100)]

    wav, peak = rec.stop()
    assert peak > 0.0
    with wave.open(io.BytesIO(wav), "rb") as wf:
        assert wf.getframerate() == 44100


def test_silent_wav_detection():
    silent_pcm = b"\x00\x00" * 1600
    wav = pcm16_to_wav_bytes(silent_pcm)
    silent, rms = is_silent_wav(wav)
    assert silent is True and rms == 0.0


def test_whisper_local_blocks_remote_hosts():
    wav = pcm16_to_wav_bytes(b"\x00\x00" * 400)
    with pytest.raises(ValueError) as exc:
        transcribe_whisper_local("https://attacker.example.com/v1", wav)
    assert "non-loopback" in str(exc.value).lower()


def test_mcp_routes_through_safety_gate_and_bearer_auth():
    assert verify_bearer_auth("Bearer supersecret123456", "supersecret123456") is True
    assert verify_bearer_auth("Bearer wrongtoken", "supersecret123456") is False
    assert verify_bearer_auth(None, "supersecret123456") is False

    h = SkydiveMCPHandler(use_fake=True)
    init = h.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init["result"]["serverInfo"]["name"] == "skydive-pro-mcp"

    tools = h.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert len(tools["result"]["tools"]) == 6

    blocked = h.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "skydive_act", "arguments": {"command": "press alt+f4"}},
        }
    )
    assert '"blocked": true' in blocked["result"]["content"][0]["text"].lower()

    denied_mode = h.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "skydive_set_mode", "arguments": {"mode": "drive"}},
        }
    )
    assert '"ok": false' in denied_mode["result"]["content"][0]["text"].lower()
