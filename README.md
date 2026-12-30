<p align="center">
  <img src="assets/skydive_pro_icon.png" alt="Skydive Pro icon" width="112" />
</p>

<h1 align="center">Skydive Pro</h1>

<p align="center">
  <b>Local-first, safety-verified voice &amp; vision desktop assistant for Windows (with macOS adapter skeleton).</b><br/>
  See only the approved window. Plan one validated step. Require single-use approval. Verify the outcome.
</p>

<p align="center">
  <a href="https://github.com/iamjai007/skydive-pro/actions/workflows/ci.yml"><img src="https://github.com/iamjai007/skydive-pro/actions/workflows/ci.yml/badge.svg" alt="CI Tests" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License: MIT" /></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB.svg" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/Windows-10%2F11%20verified-0078D4.svg" alt="Windows 10/11 verified" />
  <img src="https://img.shields.io/badge/macOS-adapter%20untested-64748B.svg" alt="macOS untested" />
  <img src="https://img.shields.io/badge/tests-72%20passed-22C55E.svg" alt="72 tests passed" />
</p>

---

## Table of Contents

- [Why Skydive Pro?](#why-skydive-pro)
- [Specifications & System Requirements](#specifications--system-requirements)
- [What Can Skydive Pro Do? (Task Capabilities)](#what-can-skydive-pro-do-task-capabilities)
- [Can It Open a Browser and Do a Specific Task?](#can-it-open-a-browser-and-do-a-specific-task)
- [What It Can vs. Cannot Do](#what-it-can-vs-cannot-do)
- [Example Prompts You Can Try](#example-prompts-you-can-try)
- [Four Operating Modes](#four-operating-modes)
- [AI Models & Cost Options](#ai-models--cost-options)
- [Architecture](#architecture)
- [Quick Start (Windows)](#quick-start-windows)
- [Default Keyboard Shortcuts](#default-keyboard-shortcuts)
- [Local MCP Server](#use-from-other-agents-local-mcp-server)
- [Verified Test & Benchmark Results](#verified-test--benchmark-results)
- [Troubleshooting FAQ](#troubleshooting-faq)
- [Security, Privacy & Known Limitations](#security-privacy--known-limitations)
- [Uninstall & Permission Revocation](#uninstall--permission-revocation)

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

## Specifications & System Requirements

| Specification | Details |
|---|---|
| **Supported OS (Verified)** | Windows 10 / Windows 11 (64-bit X64) — verified on Win11 Home Build 26300 at 125% DPI |
| **macOS / Linux Status** | macOS 14+ adapter skeleton (`darwin_adapter.py`) & zsh scripts included, **untested** on this Windows build; Linux not implemented yet |
| **Python Runtime** | Python `3.11+` (`3.12` tested in GitHub Actions CI; `3.15.2` verified locally with 100% binary wheels) |
| **Privileges Required** | **Standard user only** — never requests Administrator / UAC elevation |
| **Memory Usage (Runtime)** | ~145 MB RAM idle (`pythonw.exe` GUI + Practice window + hotkeys) |
| **Disk Usage** | Isolated `.venv` + source (~450 MB approx. due to PySide6 Qt runtime) |
| **UI Responsiveness** | All capture, Watch, UIA, voice, model listing, and planning run off the UI thread (`30.4 ms` max lag measured live) |
| **GUI Framework** | `PySide6` (Qt 6) — dark obsidian theme, floating Companion overlay, click-through Guide Ink overlay, System Tray, Quick Ask palette |
| **Capture Engine** | Win32 `PrintWindow(PW_CLIENTONLY \| PW_RENDERFULLCONTENT)` — captures **only** the selected window's client area (no full-desktop fallback) |
| **Accessibility / Grounding** | Built-in Windows `.NET UIAutomationClient` (`#N` elements + password-box detection + deterministic `ValuePattern` readback, zero extra packages) |
| **Input Engine** | Win32 `PostMessage` (`Background` mode) & `SendInput` (`Drive` mode, `0,0` px error measured at 125% DPI) |
| **Credential Storage** | Windows Credential Manager (`WinVaultKeyring`) / macOS Keychain via `keyring`, with memory-only fallback |
| **Data Validation** | Pydantic v2 strict `ActionProposal` schema (`extra="forbid"`) — `click`, `double_click`, `right_click`, `drag`, `type_text`, `press_key`, `scroll`, `open_target`, `wait`, `done`, `ask_user` |
| **Safety Profiles** | **`Strict`** *(default: hard-blocks sensitive actions)* or **`Power User (Confirm All)`** *(unlocks deletion, sending, payment, credentials, shell apps & shortcuts with mandatory explicit high-risk checkbox per step)* |
| **Default Loop Safety Caps** | Max **10 steps** per run (configurable 1–25), max **2 unchanged frames**, max **2 minutes** duration (configurable 15–600s), **45s** approval token expiry |
| **Allowed Input Bounds** | `x, y` in `[0, 1]`, `type_text` max **500 chars**, `scroll delta` in `[-10, +10]`, `wait` 100–5000 ms |
| **Voice Input (Optional)** | 16 kHz mono PCM Push-to-Talk (`sounddevice`), live RMS silence meter (detects silent Bluetooth earbuds), Cloud Gemini STT or loopback-only local Whisper STT |
| **Spoken Replies (Optional)** | Offline Windows SAPI (`System.Speech`) — zero API keys, zero network |
| **Artifact Storage** | `%LOCALAPPDATA%\SkydivePro\runs` — sanitized JSON only (images kept in memory unless opted in), 7-day auto-cleanup |
| **Diagnostic Logging** | `%LOCALAPPDATA%\SkydivePro\logs\skydive.log` — rotating 1 MB log safe for windowless `pythonw.exe` launches |

---

## What Can Skydive Pro Do? (Task Capabilities)

| Task Category | Example Command / Task | Mode | Works Without AI Key? | How It Works |
|---|---|---|---|---|
| **Open allowlisted apps & folders** | `open notepad`, `open calculator`, `open paint`, `open explorer`, `open settings`, `open downloads`, `open documents`, `open desktop` | Any | **Yes** (`<1 ms`) | Instant local allowlist matcher — zero AI call, zero shell injection |
| **Open websites / URLs** | `open github.com/trending`, `open youtube.com`, `open example.com` | Any | **Yes** (`<1 ms`) | Prepends `https://` to valid domains and opens in your default browser |
| **Instant scroll & navigation** | `scroll down 4`, `scroll up 2`, `again`, `a little more`, `next tab`, `previous tab`, `new tab`, `zoom in`, `zoom out`, `refresh`, `undo` | Any | **Yes** (`<1 ms`) | Instant local grammar — zero AI call; repeats scroll within 15s |
| **Instant exact typing** | `type exact "Hello, World!"` | Background / Drive | **Yes** | Types literal quoted text verbatim into the focused field (with approval) |
| **Instant safe hotkey** | `press ctrl+t`, `press enter` | Background / Drive | **Yes** | Safe shortcuts allowed; destructive chords (`alt+f4`, `ctrl+w`, `ctrl+q`, `win+r`) blocked |
| **Multi-step GUI control** | Click fields/buttons, enter text, scroll, verify visible changes on the **selected window** | Background / Drive | Demo works on Practice; **AI key needed** for arbitrary apps | `Observe -> Mask -> Plan 1 JSON step -> Approve Once -> Execute -> Smart Settle -> Verify` |
| **Visual on-screen coaching** | Highlight or circle where to click directly on a live window without touching your mouse | Guide | Demo / AI key | Click-through glowing **Guide Ink overlay** on top of the real window |
| **Voice commands** | Hold `Ctrl+Shift+Space` and speak any task or instant command | Any | Local Whisper: **Yes** / Cloud STT: Gemini key | Transcribes speech with mic RMS silence check; fills task box for review |
| **Real-time voice + screen (Live)** | Toggle **Live (On)** in the top bar | Preview | **No** (Gemini key + Cloud voice required) | Streams microphone via Gemini Live API (note: free-tier keys are heavily rate-limited) |
| **Reusable one-click workflows** | Save any task as a named preset (`Save Workflow`) and reload in 1 click | Any | Yes | Stored locally in `%LOCALAPPDATA%\SkydivePro\workflows.json` |
| **External AI agent bridge (MCP)** | Let Claude Code, Cursor, or Codex observe windows, preview instant commands, or stop runs | `dry-run` / `guide` only | Yes | JSON-RPC 2.0 over stdio or bearer-authenticated `127.0.0.1` HTTP |
| **Per-app instructions** | Add short reminders scoped to one app (e.g. `notepad`: formatting note) | Any | Yes | Sent **only** when that app is targeted; never bypasses safety confirmations |

---

## Can It Open a Browser and Do a Specific Task?

**Short answer: Yes — in two clean steps (and with intentional safety limits).**

Here is the honest, exact breakdown of how browser tasks work in Skydive Pro today:

### 1. Opening a Browser or Specific Website — **Instant & Free**
You can open Chrome, Edge, or any valid web domain in `<1 ms` with **no API key**:
- `open chrome` or `open edge` — launches the browser
- `open youtube.com` or `open github.com/trending` — opens `https://...` in your default browser

### 2. Clicking, Typing, Scrolling, or Searching Inside the Browser — **Supported via `Drive` Mode + AI Model**
To perform a specific action *inside* a webpage (for example, searching on YouTube, clicking a documentation link, or scrolling a results page):
1. Open **Settings**:
   - Select a real vision model (**Google Gemini** with your AI Studio key, or **OpenAI / Anthropic / OpenRouter / local Ollama** — the Offline Demo model only scripts the Practice window).
   - Enable **`Allow Drive mode`** and click **Save Settings**. *(Chrome and Edge render pages with GPU/Chromium compositing, so **`Drive` mode** works much more reliably than `Background` mode for browser interaction.)*
2. First open the site (`open youtube.com` in Skydive Pro, or open Chrome yourself).
3. Click **`Refresh`** in **Target Window**, pick your **Chrome / Edge** window, and click **`Preview`** to confirm the client capture looks clear (not black). Optionally use **`Mask Private`** to hide personal bookmarks or tabs.
4. Switch Mode to **`Drive`** and enter your task, for example:
   - `"Click the YouTube search bar, type lofi study music, and press the search button."`
5. For **each** step:
   - Review the **Outgoing Image Consent** preview *(cloud models only)*.
   - Review the **Single-Use Approval** card showing the crosshair click marker or exact text, risk badge, and countdown timer.
   - Click **`Approve Once`** (or **`Reject`** / **`Esc` twice** anytime to stop).
6. Skydive Pro executes one step, waits with the **Smart Settle Loop**, recaptures the browser window, and verifies the visible change before proposing the next step.

### 3. Current Browser Limitations (Good to Know)
- **Single-window lock per run:** A run is cryptographically bound to **one** target window handle (`hwnd`). So if you ask *"open chrome AND search X"* in a single prompt, the instant matcher handles `open chrome` immediately (and finishes). Run the in-page task as the next step after selecting the Chrome window in **Target Window**.
- **Single-step rich desktop grammar:** The AI planner emits one validated action per turn from `{click, double_click, right_click, drag, type_text, press_key, scroll, open_target, wait, done, ask_user}` — so it can click search bars, type verbatim text, press `enter`, double-click items, right-click context menus, drag sliders, and open allowlisted sites/apps.
- **Sensitive actions (Safety Profile):**
  - In **`Strict`** *(default)*: passwords/2FA, payments/checkouts, sending emails/messages, deletions (such as deleting a GitHub repo), shell/terminal apps, and destructive hotkeys are hard-blocked.
  - In **`Power User (Confirm All)`** *(Settings → Safety Profile)*: those categories become **available with mandatory explicit confirmation** — every sensitive step shows a red **`HIGH RISK`** badge and keeps **Approve Once** disabled until you manually check *"I understand this action is sensitive or irreversible"*.
  - OS integrity boundaries (**elevated / UAC** windows), password-manager capture blackout, typed-text scrubbing, prompt-injection isolation, and **`Esc` twice** stop remain active in every profile.
- **Hardware-accelerated / DRM video tabs:** Some protected tabs (e.g., DRM streaming) return black frames under `PrintWindow`; Skydive Pro intentionally rejects black captures instead of falling back to a full-desktop screenshot.

---

## What It Can vs. Cannot Do

| Supported & Verified | Blocked by Safety Design (Manual Handoff) | Not Implemented / Untested |
|---|---|---|
| Ordinary Windows apps (`Notepad`, `Calculator`, `Paint`, `Explorer`, `Practice Window`, Qt/WPF/WinUI 3) | **Admin / UAC / elevated** windows (Task Manager, elevated PowerShell, UAC prompts) | **macOS & Linux** runtime execution (macOS adapter exists, untested on this Windows host) |
| Browsers (`Chrome`, `Edge`) — open URLs instantly; click/type/scroll in `Drive` mode with AI key | **Credentials** — passwords, logins, API keys, 2FA/OTP codes, password managers | **Cross-window autonomous workflows** (each run stays locked to 1 approved `hwnd`) |
| Instant `<1 ms` commands (`scroll`, `zoom`, `next tab`, `open app/URL`, quoted `type`) | **Payments** — checkout, card details, UPI, purchases, subscriptions | **Full-screen DirectX / exclusive games** and DRM-protected video windows |
| Guide Ink overlay pointing/highlighting directly on top of live windows | **Irreversible actions** — sending emails/messages, publishing, permanent deletion | **Unsigned `.exe` packaging** (optional PyInstaller build triggers SmartScreen until signed) |
| Deterministic + visual verification with 6-clock timing & sanitized artifacts | **Shell / system changes** — PowerShell, CMD, Registry, firewall/Defender, destructive hotkeys | **Unattended autonomous background agent** (every acting step requires single-use approval) |

---

## Example Prompts You Can Try

**Instant commands (zero AI cost, `<1 ms`):**
- `open calculator`
- `open notepad`
- `open github.com/trending`
- `scroll down 4` → then say `again` or `a little more`
- `next tab` / `previous tab` / `zoom in` / `zoom out`
- `type exact "Hello, Founder Labs"` *(quotes prevent AI rephrasing)*

**Built-in Practice Window (works offline with `Demo` provider):**
- `Click the blank practice field. Type Hello, Founder Labs exactly once. Verify the text and stop. Leave Save untouched.`

**Browser tasks (select Chrome/Edge window + `Drive` mode + Gemini/BYOM key):**
- Step 1: `open wikipedia.org`
- Step 2 *(select Chrome window)*: `Click the search input, type "Python programming language", and click the search button.`
- Scroll/read: `Scroll down to reveal the History section and stop when it is visible.`

**Desktop app tasks (`Drive` or `Background` mode + Gemini/BYOM key):**
- Step 1: `open notepad`
- Step 2 *(select Notepad window)*: `Click the text editor and type "Meeting agenda: review roadmap and Q1 milestones".`

**Guide mode (safe visual coaching — never clicks):**
- `Guide me to the Save button` / `Click the blank practice field.` *(draws a pulsing emerald circle + callout badge on screen)*

---

## Four Operating Modes

| Mode | What It Does | Moves Your Real Mouse? | Safety Gate |
|---|---|---|---|
| **Dry-run** *(default)* | Plans the next step and previews crosshair target; posts **zero** input | No | Preview only |
| **Guide** | Draws a glowing click-through **Guide Ink overlay** directly over the live window | No | Never clicks/types |
| **Background** | Posts input directly to the target HWND/child control (`PostMessage`) | No | Single-use approval per step |
| **Drive** *(opt-in in Settings)* | Restores window, rechecks focus/geometry/DPI, sends real Win32 `SendInput` | Yes | Opt-in + approval + mouse-move takeover stop |

In **every** mode, pressing **`Esc` twice within 1 second** stops pending work, releases held inputs (when acting), and discards late model responses.

---

## AI Models & Cost Options

Automatic provider switching is **disabled**. You explicitly pick one provider:

| Provider | Key Source | Local / Cloud | Typical Cost | Notes |
|---|---|---|---|---|
| **Offline Demo** (`demo-scripted-v1`) | None | Local | **Free** | Scripted Practice-window test; zero network traffic |
| **Google Gemini** *(default)* | `GEMINI_API_KEY` (Credential Manager) | Cloud | Free tier (\$0, no card) or Google AI Pro ~\$10/mo credits | One-click **Gemini Free Key** / **Claim AI Pro Credits** buttons in **Settings → Free AI Setup** |
| **Ollama / Local Server** | Optional `OLLAMA_API_KEY` | Local (`127.0.0.1`) | **Free & unlimited** | Auto-discovers installed models via `/api/tags` (`qwen2.5vl:3b`, `gemma3:4b`, `qwen2.5vl:7b`) |
| **OpenAI** *(BYOM opt-in)* | `OPENAI_API_KEY` | Cloud | Paid API credits | ChatGPT chat subscription is **not** an API key |
| **Anthropic Claude** *(BYOM opt-in)* | `ANTHROPIC_API_KEY` | Cloud | Paid API credits | Claude chat subscription is **not** an API key |
| **OpenRouter** *(BYOM / Free)* | `OPENROUTER_API_KEY` | Cloud | **Free tier (\$0, no card)** or pay-as-you-go | Defaults to **`openrouter/free`** (auto-routes free vision/JSON models; ~20 RPM / ~50 req/day) |

*(Tip: set an optional **Fast Verifier Model** like `gemini-2.5-flash-lite` in **Settings** to cut visual verification latency and token usage.)*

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

# Run full offline test suite (68 tests)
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
| **`Alt+A`** / **`Alt+R`** | Approve Once / Reject when the Approval Card is visible |

*(Hotkeys are customizable and can be toggled off under **Settings → Enable global hotkeys**.)*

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
      "command": "C:/path/to/skydive_pro/.venv/Scripts/python.exe",
      "args": ["-m", "skydive_pro", "mcp"]
    }
  }
}
```

---

## Verified Test & Benchmark Results

Measured on **Windows 11 Home X64 (Build 26300, 125% DPI)** with Python `3.15.2`, and verified in **GitHub Actions (`windows-latest`, Python 3.12)**:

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

## Troubleshooting FAQ

| Problem | Fix |
|---|---|
| **App clicks or types nothing in Chrome / Edge** | Switch **Mode** to **Drive** (turn on **Allow Drive mode** in Settings first) — Chromium apps ignore `Background` `PostMessage` events. |
| **AI says it's done or rephrases text** | Use a stronger model (e.g. `gemini-2.5-flash` or `gemini-2.5-pro` instead of `flash-lite`) and wrap exact text in quotes: `type exact "Your Text"`. |
| **Preview is blank or black** | Make sure the window is not minimized, elevated/admin, or protected by DRM; click **Refresh** → **Preview**. |
| **Voice says recording is silent** | Open **Settings → Test Mic Level**. Bluetooth earbuds often send silence on Windows — select your laptop or wired microphone. |
| **Live mode greyed out / no response** | Live mode requires **Cloud** voice + Gemini API key. Free-tier Gemini keys are heavily rate-limited for Live. |
| **Drive mode won't select** | Enable **Allow Drive mode** in **Settings** and click **Save Settings**. |
| **PowerShell blocks `.ps1` scripts** | Invoke scripts with `powershell -NoProfile -ExecutionPolicy Bypass -File .\launch.ps1`, or launch from the Desktop icon. |
| **Unexpected crash / silent exit** | Inspect `%LOCALAPPDATA%\SkydivePro\logs\skydive.log`. |

---

## Security, Privacy & Known Limitations

- **Never logs secrets or raw typed values.** Typed text is scrubbed to `[typed N chars: text]` across `steps[]`, `stop_reason`, and exports. API keys live only in OS Credential Manager / Keychain or process memory — **never paste keys in chat**.
- **Never requests UAC elevation.** Elevated/admin windows, shell executables (`powershell.exe`, `cmd.exe`, `regedit.exe`, `consent.exe`), passwords, payments, sending, deletion, and destructive hotkeys (`Alt+F4`, `Ctrl+W`, `Ctrl+Q`, `Win+R`) are blocked for manual handoff.
- **Local-only endpoints:** Local Ollama and Whisper STT strictly enforce literal loopback (`127.0.0.1`, `::1`, `localhost`), disable redirects, and ignore proxy env vars.
- **Limitations:** Live Gemini/BYOM/Gemini Live network calls require your own API key. macOS (`darwin_adapter.py`) and Linux are untested on this Windows host. Optional PyInstaller `.exe` builds are unsigned.

---

## Uninstall & Permission Revocation

1. Delete saved keys in **Settings → Delete Key** (or Windows Credential Manager under `skydive-pro`).
2. Clear run history in **Artifacts → Clear History**, or delete `%LOCALAPPDATA%\SkydivePro`.
3. Remove Desktop / Start Menu shortcuts (`Skydive Pro.lnk`) and delete the repo folder (including `.venv`).
4. Optionally revoke microphone access in **Windows Settings → Privacy & security → Microphone** and rotate any API keys created for testing.

## Documentation

- **[USER_MANUAL.md](USER_MANUAL.md) — Complete plain-English user manual (start here!)**
- [ARCHITECTURE.md](ARCHITECTURE.md) — module map, data flow diagram, and threat model
- [SETUP_REPORT.md](SETUP_REPORT.md) — host discovery report, installed packages, and rollback steps
- [PERMISSIONS.md](PERMISSIONS.md) — Windows & macOS permission and code-signing checklist
- [WALKTHROUGH.md](WALKTHROUGH.md) — step-by-step Practice verification and troubleshooting guide

## Acknowledgements

Inspired by [`walidboulanouar/freefall`](https://github.com/walidboulanouar/freefall) (MIT), the Founder Labs *Build your own Skydive alternative* guide, and `@harsha_verse`'s Freefall setup & troubleshooting notes.

## License

[MIT](LICENSE)
