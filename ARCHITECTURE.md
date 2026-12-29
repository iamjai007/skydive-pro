# Skydive Pro Architecture

## High-Level Data Flow

```mermaid
flowchart LR
    U[User Task or Voice PTT] --> IC{Instant Command?}
    IC -->|scroll / hotkey / open / quoted type| POL
    IC -->|multi-step task| CAP[Client-Area Capture<br/>PrintWindow PW_CLIENTONLY]
    CAP --> MASK[Privacy Masking & Crop<br/>Password Fields Blacked Out]
    MASK --> CON{Outgoing Consent<br/>Cloud Only}
    CON -->|Approved| PRV[Selected Provider<br/>Gemini default / BYOM / Demo]
    PRV -->|1 strict JSON step| VAL[Pydantic Schema Gate<br/>extra=forbid]
    VAL --> POL[Safety Policy Gate<br/>Blocks creds/pay/send/del/shell/UAC]
    POL -->|Dry-run / Guide| OVL[Overlay Preview / Guide Ink]
    POL -->|Background / Drive| TOK[Single-Use Approval Token<br/>run + hwnd + frame + action + ttl]
    TOK -->|Approved Once| RE[Recheck Focus, PID, Geometry & DPI]
    RE --> EX[Single-Step Executor<br/>PostMessage or SendInput]
    EX --> VER[Verifier<br/>Deterministic Readback or Visual Diff]
    VER --> ART[Artifacts Store<br/>Sanitized JSON + 6-Clock Metrics]
    ES[Global Esc×2 / Mouse Takeover / Stop] -.->|Cancels, releases keys, discards late reply| EX
```

## Module Map (`src/skydive_pro/`)

| Module | Responsibility |
|---|---|
| `config.py` | App data paths, non-secret `AppSettings`, safety caps, provider catalog |
| `models.py` | Strict Pydantic v2 contracts (`ActionProposal`, `ApprovalToken`, `WindowGeometry`, `RunRecord`, `ClockMetrics`) |
| `credentials.py` | OS vault storage (Windows Credential Manager / macOS Keychain via `keyring`) + memory-only fallback |
| `privacy.py` | Secret scrubbing, password-manager detection, solid-black masking before hashing/crop, typed-text redaction, prompt-injection tag isolation |
| `platform/win32_adapter.py` | Native Windows `PrintWindow`, `SendInput`, `PostMessage`, elevation detection, DPI scaling, global Double-Esc monitor, offline SAPI TTS |
| `platform/darwin_adapter.py` | macOS `ScreenCaptureKit` / `Quartz` adapter skeleton (**untested** on this Windows host) |
| `platform/fake_adapter.py` | Deterministic offline Practice fixture simulator for unit tests & `--fake` mode |
| `capture.py` | Window capture pipeline, blank/uniform rejection, SHA-256 frame hashing, exact crop/DPI/multi-monitor coordinate math |
| `instant.py` | `<1ms` local grammar matcher (`scroll`, `again`, `a little more`, hotkeys, quoted `type`, allowlisted `open`) |
| `policy.py` | Hard blocklist for credentials, payments, sending, deletion, shell tools, security dialogs, destructive hotkeys, UAC; single-use `ApprovalRegistry` |
| `providers/gemini_provider.py` | Official `google-genai` SDK: model listing, synthetic image+schema probe, structured JSON step planning, visual verification, audio STT |
| `providers/byom_providers.py` | Thin `httpx` opt-in adapters for OpenAI, Anthropic, OpenRouter, loopback-only Ollama (zero silent switching) |
| `providers/demo_provider.py` | Scripted offline Demo planner for key-free Practice verification |
| `executor.py` | Single-step execution enforcing mode, token validation, and live focus/geometry/DPI recheck |
| `verifier.py` | Deterministic readback (Practice field) -> local pixel delta -> visual diff (never repeats uncertain click) |
| `voice.py` | 16 kHz PCM Push-to-Talk, live RMS silence detection, loopback-only local Whisper STT (no redirects/proxies) |
| `live.py` | Opt-in Gemini Live real-time session controller (Cloud voice + API key required) |
| `app_notes.py` | Per-app context notes stored locally (never bypass confirmations) |
| `artifacts.py` | Memory-only image default, sanitized run JSON, 7-day auto-cleanup, MD/JSON export + preview |
| `controller.py` | Thread-safe off-UI-thread orchestrator with monotonic generation IDs to discard late responses |
| `mcp_server.py` | Local JSON-RPC 2.0 MCP server (stdio + bearer-authenticated loopback HTTP) restricted to `dry-run`/`guide` |
| `ui/*` | Obsidian dark PySide6 UI: `MainWindow`, `ImageCanvas`, `CompanionOverlay`, `PracticeWindow`, `PermissionsTab`, `ArtifactsTab`, `SettingsTab` |

## Security & Threat Model

1. **Prompt Injection:** Visible text and UI element labels are wrapped in `<UNTRUSTED_SCREEN_DATA>` tags (with delimiter breakout stripping). Only `USER_TASK` defines the goal.
2. **Coordinate Spoofing / Window Drift:** Approvals bind to `run_id`, `window_hwnd`, `window_pid`, `frame_hash` (post-masking SHA-256), `action_digest`, and `expires_at`. Live window geometry, PID, DPI, and foreground handle are rechecked right before execution.
3. **Secret & Typed-Text Leakage:** Keys live in OS Credential Manager or memory only. Typed values are replaced with `[typed N chars: text]` and appended to the in-run redaction list so they never land in `steps[]`, `stop_reason`, or exports.
4. **Privilege Boundary:** Never requests UAC elevation; refuses elevated targets and shell/admin executables (`powershell.exe`, `cmd.exe`, `regedit.exe`, `consent.exe`, etc.).
5. **Local Network Guardrails:** Local Ollama and Whisper STT endpoints strictly enforce literal loopback (`127.0.0.1`, `::1`, `localhost`), disable HTTP redirects, and ignore proxy env vars. MCP HTTP requires `SKYDIVE_MCP_TOKEN` (>=16 chars) and binds only to loopback.
