"""Tests for Voice silence/loopback security and MCP tool routing/bearer auth."""

import pytest

from skydive_pro.mcp_server import SkydiveMCPHandler, verify_bearer_auth
from skydive_pro.voice import is_silent_wav, pcm16_to_wav_bytes, transcribe_whisper_local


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
