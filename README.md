# Skydive Pro

**Local-first, safety-verified voice & vision desktop assistant for Windows and macOS.**

Skydive Pro unifies the strongest ideas from:
1. **Freefall v0.4.0 (`walidboulanouar/freefall`)** — fast UX, four operating modes (`Dry-run`, `Guide`, `Background`, `Drive`), floating companion overlay, `<1ms` instant commands (no AI cost), Push-to-Talk + mic silence diagnostics, loopback-only local Whisper STT, optional Gemini Live mode, BYOM multi-provider support, per-app notes, auto-blackout for password managers, typed-text sanitization, 6-clock latency profiling, and local MCP server.
2. **Founder Labs — "Build your own Skydive alternative"** — strict single-step structured JSON contract (`extra="forbid"`), native client-area window capture (`PrintWindow` client-only, never full desktop fallback), interactive crop & privacy masking, outgoing image consent preview, single-use action-bound approval tokens, DPI/multi-monitor coordinate conversion, hard safety blocks (credentials, payments, sending, deletion, shell access, UAC/elevated targets), global Double-Esc emergency stop, deterministic + visual verification, built-in Practice window, Windows Credential Manager via `keyring`, Artifacts tab with MD/JSON export preview and 7-day auto-cleanup, and offline `pytest` failure-path suite.
3. **`freefall_jarvis_setup_guide.pdf` (@harsha_verse)** — practical setup & troubleshooting guardrails: live RMS mic level meter to catch silent Bluetooth earbuds, exact quoted typing (`type "exact text"`), Drive-mode opt-in guard, Cloud vs local Whisper guidance, and Live free-tier rate-limit warnings.

---

## Quick Launch (Windows)

```powershell
# Launch the desktop app (uses isolated .venv)
.\launch.ps1

# Launch directly with the built-in Practice window open
.\launch.ps1 --open-practice

# Launch fully offline with simulated fixture window (zero API keys, zero OS input)
.\launch.ps1 --fake --open-practice

# Check host readiness, vault backend, and permissions
.\launch.ps1 doctor

# Run an offline scripted demo via CLI
.\launch.ps1 run --fake --provider demo --mode background --text "Click the blank practice field. Type Hello, Founder Labs exactly once. Verify the text and stop. Leave Save untouched."

# Print 6-clock Markdown report of the latest run
.\launch.ps1 replay

# Start the local MCP server (stdio)
.\launch.ps1 mcp

# Run offline latency & safety gate benchmarks
.\launch.ps1 bench --iterations 60

# Optional standalone Windows .exe build (unsigned local build)
.\build_exe.ps1
```

First-time setup on another Windows machine:
```powershell
.\setup.ps1
```

On macOS *(marked **untested** on this Windows build host)*:
```zsh
./setup.sh
./launch.sh
```

---

## Four Operating Modes

| Mode | Behavior | Moves Physical Cursor? | Safety Gate |
|---|---|---|---|
| **Dry-run** *(default)* | Plans step, shows crosshair & companion preview; posts **zero** input | No | Preview only |
| **Guide** | Draws overlay circles/highlights & labels to show you where to act | No | Never clicks/types |
| **Background** | Posts input directly to target HWND/child controls | No | Single-use approval per step |
| **Drive** *(opt-in in Settings)* | Restores target window, verifies focus & geometry, uses `SendInput` | Yes | Opt-in + single-use approval + mouse takeover stop |

In **every** mode, pressing **`Esc` twice within 1 second** triggers the global emergency stop, cancels pending work, releases held keys/buttons, and discards late model responses.

---

## Key Features

- **Gemini-first, Zero Silent Switching:** Uses the official `google-genai` SDK (`gemini-2.5-flash` default) with structured JSON schemas, accessible model listing, and synthetic image+JSON probe. Also supports **Offline Demo** (zero key, zero network) and opt-in **OpenAI**, **Anthropic**, **OpenRouter**, and **loopback-only Ollama**. Automatic provider switching is disabled; enable **Strict Gemini-only mode** in Settings if desired.
- **Instant Commands (`<1ms`, zero API calls):** `"scroll down 4"`, `"again"`, `"a little more"`, `"next tab"`, `"previous tab"`, `"zoom in"`, `"zoom out"`, `"press ctrl+t"`, `"type exact \"Hello\""`, `"open notepad"`, `"open github.com/trending"`. Every command still passes through the safety gate and active mode.
- **Client-Area Capture + Interactive Privacy Editor:** Captures ONLY the selected window's client area via Win32 `PrintWindow(PW_CLIENTONLY | PW_RENDERFULLCONTENT)`. Automatically rejects black/blank/obscured captures, refuses elevated/UAC targets, blacks out password-manager windows & password fields, and lets you draw **crop** and **opaque black mask** regions before anything leaves your device.
- **Voice & Live Diagnostics:** Push-to-Talk microphone capture with live RMS level bar (detects silent Bluetooth earbuds), Cloud Gemini STT, loopback-only local Whisper STT (`127.0.0.1` / `::1`, no redirects/proxies), optional offline Windows SAPI spoken replies, and opt-in **Gemini Live** duplex mode (disabled whenever Local Whisper is selected).
- **Windows UI Automation (`#N` Grounding + Universal Readback):** Enumerates controls in modern Qt, WPF, WinUI 3, Chrome, Edge, and Electron windows as `#N` bounding boxes with zero extra dependencies (`win_uia.py`). Password fields never expose `Name` or `ValuePattern` — only bounding boxes for automatic solid-black redaction.
- **Full-Screen Click-Through Guide Ink Overlay:** In **Guide** mode, draws glowing pulsing circles, highlight rectangles, directional arrows, and callout badges directly over the live target window without blocking clicks or stealing focus (`guide_overlay.py`).
- **System Tray + Quick Ask Palette (`Ctrl+Alt+K`) + Global Push-to-Talk (`Ctrl+Space`):** Trigger voice commands or instant commands from any app (`hotkeys.py`, `quick_palette.py`), plus a live change-gated **Watch** preview toggle and optional **Fast Verifier Model** (e.g. `gemini-2.5-flash-lite`).
- **Per-App Context Notes:** Short instructions sent only while that app is targeted (never bypass confirmations or safety blocks).
- **Local MCP Server (`skydive-pro mcp`):** Exposes 6 JSON-RPC 2.0 tools (`skydive_observe`, `skydive_run_task`, `skydive_task_status`, `skydive_act`, `skydive_stop`, `skydive_set_mode`) over stdio or bearer-authenticated loopback HTTP (`127.0.0.1` only, requires `SKYDIVE_MCP_TOKEN`).
- **Artifacts & 6-Clock Telemetry:** Every step logs `observation_ms`, `transport_ms`, `inference_ms`, `dispatch_ms`, `app_response_ms`, and `feedback_ms`. Images stay **in memory only** unless you opt in. Export preview verifies no secrets or raw typed text leak before writing Markdown/JSON. Auto-cleans runs after 7 days.

---

## Run Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

---

## Uninstall & Permission Revocation

1. Remove stored API keys in the app (**Settings → Delete Key**) or in **Windows Credential Manager** under `skydive-pro`.
2. Delete run artifacts in **Artifacts → Clear History**, or remove `%LOCALAPPDATA%\SkydivePro`.
3. Delete the project folder (`c:\Users\jaide\Desktop\skydive_pro`) including `.venv`.
4. (Optional) Revoke microphone access under **Windows Settings → Privacy & security → Microphone**.
5. (Optional) If you created an API key in Google AI Studio solely for testing, delete/rotate it in AI Studio.
6. On macOS *(untested here)*: remove the app and toggle off Screen & System Audio Recording, Accessibility, and Microphone in **System Settings → Privacy & Security**.

---

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — module architecture, Mermaid data-flow diagram, and threat model
- [SETUP_REPORT.md](SETUP_REPORT.md) — host discovery report, installed packages, rollback steps
- [PERMISSIONS.md](PERMISSIONS.md) — Windows & macOS permission checklist and signing requirements
- [WALKTHROUGH.md](WALKTHROUGH.md) — first-run Practice verification walkthrough & test results

## License

MIT.
