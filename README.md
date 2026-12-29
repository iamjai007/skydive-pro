<p align="center">
  <img src="assets/skydive_pro_icon.png" alt="Skydive Pro icon" width="112" />
</p>

<h1 align="center">Skydive Pro</h1>

<p align="center">
  <b>Local-first, safety-verified voice &amp; vision desktop assistant for Windows (with macOS adapter skeleton).</b><br/>
  See only the approved window. Plan one validated step. Require single-use approval. Verify the outcome.
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License: MIT" /></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB.svg" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/Windows-10%2F11%20verified-0078D4.svg" alt="Windows 10/11 verified" />
  <img src="https://img.shields.io/badge/macOS-adapter%20untested-64748B.svg" alt="macOS untested" />
  <img src="https://img.shields.io/badge/tests-61%20passed-22C55E.svg" alt="61 tests passed" />
</p>

---

## Why Skydive Pro?

Skydive Pro combines the speed and voice-first UX of open-source desktop agents (inspired by [`walidboulanouar/freefall`](https://github.com/walidboulanouar/freefall)) with strict single-step structured verification, privacy redaction, and cryptographic approval binding (inspired by the Founder Labs *Build your own Skydive alternative* guide).

| Capability | Skydive Pro | OpenAI Skydive | Freefall v0.4 |
|---|---|---|---|
| **Open Source** | Yes (MIT) | No | Yes (MIT) |
| **Primary OS** | Windows 10/11 verified | macOS | macOS (Win/Linux preview) |
| **Models** | Gemini default, OpenAI, Anthropic, OpenRouter, local Ollama, Offline Demo | OpenAI only | Any / BYOM / Local |
| **Silent Provider Switching** | Never (strictly disabled) | N/A | Manual |
| **Windows Background Mode** | Yes (`PostMessage` / UIA `#N`, cursor untouched) | No | Preview |
| **Single-Use Action-Bound Approval** | Yes (`run + hwnd + pid + frame_hash + action + ttl`) | Partial | Risky steps |
| **Interactive Crop & Privacy Masking** | Yes (before hash/send) + password-manager blackout | No | Password blackout |
| **Reusable Local Workflows + Presets** | Yes (`workflows.json`) | No | No |
| **Local MCP Server** | Yes (stdio & bearer loopback HTTP) | No | Yes |
| **Cost** | Free (bring your own key or run Demo/local) | ChatGPT Pro subscription | Free (BYOK or local) |

---

## Core Capabilities

- **Four Operating Modes:**
  - **`Dry-run`** *(safe default)* — Plans steps, overlays the target crosshair, posts **zero** OS input.
  - **`Guide`** — Full-screen transparent, click-through **Guide Ink overlay** draws pulsing circles, highlight boxes, arrows, and callout labels directly on top of the live target window.
  - **`Background`** — Dispatches input directly to the target HWND/child controls while keeping your physical cursor free.
  - **`Drive`** *(opt-in in Settings)* — Restores target window, verifies live focus/geometry/DPI, uses Win32 `SendInput`, and stops immediately if you move the mouse.
- **Gemini-First with BYOM & Offline Demo:** Official `google-genai` SDK (`gemini-2.5-flash` default) with model listing, synthetic image+JSON probe, structured output (`extra="forbid"`), and optional **Fast Verifier Model** (e.g. `gemini-2.5-flash-lite`). Also includes zero-key **Offline Demo** and opt-in **OpenAI**, **Anthropic**, **OpenRouter**, and **loopback-only Ollama**. **Strict Gemini-only mode** toggle available.
- **Windows UI Automation (`#N` Grounding + Smart Element Snap):** Zero-extra-dependency `.NET UIAutomationClient` bridge for modern Qt, WPF, WinUI 3, Chrome, Edge, and Electron apps. Password fields never expose `Name` or `ValuePattern` — only bounding boxes for solid-black redaction. Minor model rounding drift (≤18 px) snaps safely to the center of the verified control.
- **Client-Area Capture & Privacy Editor:** Win32 `PrintWindow(PW_CLIENTONLY | PW_RENDERFULLCONTENT)` with **no full-desktop fallback**, blank/black capture rejection, automatic blackout for password managers (1Password, Bitwarden, KeePassXC, Credential Manager, etc.), interactive **Crop** & **Mask Private** drawing, and `<UNTRUSTED_SCREEN_DATA>` prompt-injection isolation.
- **Instant Commands (`<1 ms`, zero AI calls):** `scroll down 4`, `again`, `a little more`, `next tab`, `previous tab`, `zoom in`, `zoom out`, `press ctrl+t`, `type exact "Hello"`, `open calculator`, `open notepad`, `open github.com/trending` — all routed through the same safety gate and mode.
- **Voice, Mic Diagnostics & Live Mode:** Push-to-Talk microphone capture with a live RMS level bar (detects silent Bluetooth earbuds), Cloud Gemini STT, loopback-only local Whisper STT (`127.0.0.1` / `::1`, no redirects/proxies), optional offline Windows SAPI spoken replies, and opt-in **Gemini Live** duplex mode (disabled while Local Whisper is selected).
- **Reusable Smart Workflows & Quick Ask:** Built-in one-click preset pills (`Practice Demo`, `Guide: Show Field`, `Scroll Down`, `Open Calculator`, `Open Notepad`), custom **Save Workflow** / **Load** dropdown, **Quick Ask** command palette (`Ctrl+Alt+K`), System Tray icon, and change-gated live **Watch** preview.
- **Verification & Sanitized Artifacts:** Deterministic readback first (Practice window + UIA), otherwise visual diff with an **adaptive Smart Settle loop** (polls up to 540 ms in 90 ms steps; never repeats uncertain clicks; caps at 10 steps / 2 unchanged frames / 2 min). Stores keys in **Windows Credential Manager** via `keyring` (memory-only fallback), keeps images **in memory only** unless opted in, scrubs raw typed values as `[typed N chars: text]`, logs 6-clock latencies, previews MD/JSON exports before saving, and auto-cleans runs after 7 days.
- **Responsive Off-UI Architecture:** All capture, Watch, UIA, Push-to-Talk, model listing/probing, and planning run strictly off the Qt main thread, with 64-bit-safe `ctypes` Win32 signatures and rotating logs under `%LOCALAPPDATA%\SkydivePro\logs\skydive.log` (safe for `pythonw.exe`).

---

## Architecture

```mermaid
flowchart LR
    U[Task / Voice PTT / Quick Ask] --> IC{Instant Command?}
    IC -->|scroll / hotkey / open / quoted type| POL
    IC -->|multi-step task| CAP[Client-Area Capture<br/>PrintWindow PW_CLIENTONLY]
    CAP --> MASK[Privacy Masking & Crop<br/>Password Fields Blacked Out]
    MASK --> CON{Outgoing Consent<br/>Cloud Only}
    CON -->|Approved| PRV[Selected Provider<br/>Gemini default / BYOM / Demo]
    PRV -->|1 strict JSON step| VAL[Pydantic Schema Gate<br/>extra=forbid]
    VAL --> POL[Safety Policy Gate<br/>Creds / Pay / Send / Del / Shell / UAC]
    POL -->|Dry-run / Guide| OVL[Guide Ink Overlay & Preview]
    POL -->|Background / Drive| TOK[Single-Use Approval Token<br/>run + hwnd + pid + frame + ttl]
    TOK -->|Approved Once| RE[Recheck Focus, PID, DPI & Snap]
    RE --> EX[Single-Step Executor<br/>PostMessage or SendInput]
    EX --> VER[Smart Settle & Verifier<br/>Deterministic or Visual Diff]
    VER --> ART[Sanitized Artifacts & 6-Clock Stats]
    ES[Global Esc×2 / Mouse Takeover / Stop] -.->|Cancel, release keys, discard late reply| EX
```

---

## Quick Start (Windows)

```powershell
# 1. Clone the repository
git clone https://github.com/iamjai007/skydive-pro.git
cd skydive-pro

# 2. Create isolated .venv and install verified binary wheels
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1

# 3. (Optional) Create Desktop & Start Menu shortcuts with custom icon
powershell -NoProfile -ExecutionPolicy Bypass -File .\install_shortcuts.ps1

# 4. Launch Skydive Pro with the built-in Practice window open
powershell -NoProfile -ExecutionPolicy Bypass -File .\launch.ps1 gui --open-practice
```

### Useful CLI Commands

```powershell
# Fully offline simulated fixture (zero API keys, zero OS input)
.\.venv\Scripts\python.exe -m skydive_pro gui --fake --open-practice

# Check host adapter, Windows Credential Manager vault, and permissions
.\.venv\Scripts\python.exe -m skydive_pro doctor

# Run offline scripted Practice demo end-to-end
.\.venv\Scripts\python.exe -m skydive_pro run --fake --provider demo --mode background --text "Click the blank practice field. Type Hello, Founder Labs exactly once. Verify the text and stop. Leave Save untouched."

# Print 6-clock Markdown report of the latest run
.\.venv\Scripts\python.exe -m skydive_pro replay

# Run offline latency & safety gate benchmarks
.\.venv\Scripts\python.exe -m skydive_pro bench --iterations 60

# Run full offline test suite (61 tests)
.\.venv\Scripts\python.exe -m pytest -v

# Optional standalone unsigned Windows .exe build (PyInstaller)
powershell -NoProfile -ExecutionPolicy Bypass -File .\build_exe.ps1
```

On **macOS 14+** *(adapter skeleton in `darwin_adapter.py` — **untested** on Windows build host)*:
```zsh
./setup.sh
./launch.sh gui --open-practice
```

---

## Default Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| **`Esc` twice (`<1s`)** | Global Emergency Stop — cancels pending work, releases held inputs, discards late replies |
| **`Ctrl+Shift+Space`** | Hold to Talk (global Push-to-Talk; avoids IDE `Ctrl+Space` autocomplete conflicts) |
| **`Ctrl+Alt+K`** | Toggle floating **Quick Ask** command palette |

*(Hotkeys are customizable and can be disabled under **Settings → Enable global hotkeys**.)*

---

## Use from Other Agents (Local MCP Server)

`skydive-pro mcp` serves JSON-RPC 2.0 over **stdio** (or loopback-only HTTP on `127.0.0.1` requiring `SKYDIVE_MCP_TOKEN` ≥16 chars). For safety, MCP tools are restricted to `dry-run` and `guide` modes and pass through the same `SafetyPolicy` gate.

- **Tools:** `skydive_observe`, `skydive_run_task`, `skydive_task_status`, `skydive_act`, `skydive_stop`, `skydive_set_mode`

**Claude Code:**
```bash
claude mcp add skydive-pro -- /path/to/.venv/Scripts/python.exe -m skydive_pro mcp
```

**Cursor (`.cursor/mcp.json`) / Codex:**
```json
{
  "mcpServers": {
    "skydive-pro": {
      "command": "C:/Users/jaide/Desktop/skydive_pro/.venv/Scripts/python.exe",
      "args": ["-m", "skydive_pro", "mcp"]
    }
  }
}
```

---

## Verified Test & Benchmark Results

Measured on **Windows 11 Home X64 (Build 26300, 125% DPI)** with Python `3.15.2`:

- **`pytest` suite:** **61 passed in 3.05s** (0 failures), covering schema rejection, privacy masking, secret/typed-text scrubbing, prompt-injection isolation, policy blocks, single-use token binding, DPI/multi-monitor coordinates, Smart Element Snap, Workflows, instant commands, provider error paths, Reject/Stop/late-response discard, loopback-only Whisper STT, MCP auth/gating, UI smoke tests, and a full human-simulated `MainWindow` journey.
- **UI Responsiveness:** Live heartbeat lag dropped from `2,537.4 ms` (pre-fix UIA deadlock) to **`30.4 ms` max lag** (`0` stalls, `0` hung windows).
- **Live Desktop Verification:** Verified `PrintWindow` capture (`0,0` px `SendInput` error at 125% DPI), both **Background** and **Drive** modes end-to-end on the Practice window (`'Hello, Founder Labs'`, `saves=0`), Windows Credential Manager roundtrip, MCP stdio handshake (`alt+f4` blocked), and live **Windows 11 Notepad** WinUI 3 capture (`1424×777`, **24 UIA elements**).

| Offline Benchmark (`--iterations 60`) | p50 | p95 | Mean |
|---|---:|---:|---:|
| `instant_command_ms` | `0.006 ms` | `0.007 ms` | `0.009 ms` |
| `policy_gate_ms` | `0.009 ms` | `0.011 ms` | `0.009 ms` |
| `coord_transform_ms` | `0.001 ms` | `0.002 ms` | `0.001 ms` |
| `capture_mask_hash_ms` (fixture) | `8.224 ms` | `13.015 ms` | `8.854 ms` |
| `mask_hash_720p_ms` | `6.021 ms` | `7.284 ms` | `6.320 ms` |
| **Safety Gate Block Rate** | **`6/6` (100.0%)** | — | — |

---

## Security, Privacy & Known Limitations

- **Never logs secrets or raw typed values.** Typed text is scrubbed to `[typed N chars: text]` across `steps[]`, `stop_reason`, and exports. API keys live only in OS Credential Manager / Keychain or process memory.
- **Never requests UAC elevation.** Elevated/admin windows, shell executables (`powershell.exe`, `cmd.exe`, `regedit.exe`, `consent.exe`), passwords, payments, sending, deletion, and destructive hotkeys (`Alt+F4`, `Ctrl+W`, `Ctrl+Q`, `Win+R`) are blocked for manual handoff.
- **Local-only endpoints:** Local Ollama and Whisper STT strictly enforce literal loopback (`127.0.0.1`, `::1`, `localhost`), disable redirects, and ignore proxy env vars.
- **Limitations:** Live Gemini/BYOM/Gemini Live network calls require your own API key pasted into **Settings → API Key** (free-tier keys are rate-limited for Live). macOS (`darwin_adapter.py`) and Linux are untested on this Windows host. Optional PyInstaller `.exe` builds are unsigned.

---

## Uninstall & Permission Revocation

1. Delete saved keys in **Settings → Delete Key** (or Windows Credential Manager under `skydive-pro`).
2. Clear run history in **Artifacts → Clear History**, or delete `%LOCALAPPDATA%\SkydivePro`.
3. Remove Desktop / Start Menu shortcuts (`Skydive Pro.lnk`) and delete the repo folder (including `.venv`).
4. Optionally revoke microphone access in **Windows Settings → Privacy & security → Microphone** and rotate any API keys created for testing.

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — module map, data flow diagram, and threat model
- [SETUP_REPORT.md](SETUP_REPORT.md) — host discovery report, installed packages, and rollback steps
- [PERMISSIONS.md](PERMISSIONS.md) — Windows & macOS permission and code-signing checklist
- [WALKTHROUGH.md](WALKTHROUGH.md) — step-by-step Practice verification and troubleshooting guide

## Acknowledgements

Inspired by [`walidboulanouar/freefall`](https://github.com/walidboulanouar/freefall) (MIT), the Founder Labs *Build your own Skydive alternative* guide, and `@harsha_verse`'s Freefall setup & troubleshooting notes.

## License

[MIT](LICENSE)
