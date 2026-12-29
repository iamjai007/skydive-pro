# Setup Report — Skydive Pro

## Host Discovery Summary

| Item | Detected Value |
|---|---|
| Operating System | Microsoft Windows 11 Home Single Language (Build 26300, 64-bit) |
| CPU Architecture | `X64` |
| Shell | Windows PowerShell 5.1 |
| Interactive Desktop | `True` (`Console` session; native desktop, not WSL/container/SSH) |
| Workspace Path | `c:\Users\jaide\Desktop\skydive_pro` (writable, empty prior to build) |
| Free Disk Space (`C:`) | `751.57 GB` |
| Pre-installed Pythons | Python `3.10.11` (64-bit), Python `3.15.2` (64-bit) |
| `winget` | Available (`Python.Python.3.12` v3.12.10 confirmed via `winget show`) |
| `git` / `node` | `git 2.56.1.2`, `node 26.15.1.0` |

*Note: No usernames, API keys, credentials, or environment dumps are recorded in this report.*

## Python Environment Chosen

- Isolated virtual environment: `.venv/` created using existing 64-bit **Python 3.15.2** (avoided modifying system software or installing an extra Python because 100% of required packages shipped verified Windows X64 binary wheels).
- `setup.ps1` supports Python `3.12` first when present, and falls back to `3.13` / `3.14` / `3.15` / `3.11`.
- Exact tested dependency lockfile: [requirements-lock-win-x64.txt](requirements-lock-win-x64.txt).

## Installed Packages (Binary Wheels Only, Inside `.venv`)

| Package | Version | Purpose |
|---|---|---|
| `PySide6` | `6.12.1` | Native desktop UI, Practice window, Companion overlay |
| `google-genai` | `3.12.0` | Official Gemini API SDK (structured JSON, vision, STT, Live) |
| `pydantic` | `2.14.4` | Strict `extra="forbid"` response & config contracts |
| `Pillow` | `13.0.0` | Image masking, cropping, hashing, frame checks |
| `keyring` | `25.7.0` | Windows Credential Manager secure key storage |
| `httpx` | `0.29.0` | Thin BYOM HTTP adapters & loopback-only Whisper STT |
| `pywin32` | `312` | Windows native integration support |
| `sounddevice` | `0.5.6` | Optional Push-to-Talk microphone & RMS silence meter |
| `websockets` | `17.4` | Optional Gemini Live duplex transport |
| `pytest` | `9.2.0` | Offline unit & failure-path test suite |
| `setuptools` | `84.2.1` | Editable package install (`skydive-pro`) |

`pip check` output: `No broken requirements found.`

## Rollback Steps

1. Delete `.venv\` inside `c:\Users\jaide\Desktop\skydive_pro` to remove every installed Python package completely (zero global site-packages were touched).
2. Remove `%LOCALAPPDATA%\SkydivePro` if you want to clear non-secret settings and run artifacts.
3. No shell execution policies, registry keys, system PATH entries, or OS permissions were modified.

## Platform Verification Status

- **Windows 11 X64:** Built, unit-tested, and live `PrintWindow` capture verified on this host.
- **macOS 14+ (Apple Silicon):** Adapter skeleton (`darwin_adapter.py`) and zsh scripts (`setup.sh`, `launch.sh`) provided; **UNTESTED** on this Windows host.
- **Linux:** Not built or tested on this host.
