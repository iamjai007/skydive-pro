# Permissions & Code Signing Checklist

## Windows 10 / 11 *(Verified Host)*

Skydive Pro runs strictly at **normal user privilege** — it never requests Administrator elevation.

| Capability | Windows Permission / Mechanism | How Checked / Revoked |
|---|---|---|
| Window client capture | Win32 `PrintWindow(PW_CLIENTONLY \| PW_RENDERFULLCONTENT)` on ordinary windows | Elevated/UAC targets are automatically refused |
| Input injection | Win32 `SendInput` (Drive mode, opt-in) / `PostMessage` (Background mode) | Single-use approval token per step + `Esc×2` stop |
| Credential vault | Windows Credential Manager (`skydive-pro`) via `keyring` | Delete in **Settings → Delete Key** or Windows Credential Manager |
| Artifact storage | `%LOCALAPPDATA%\SkydivePro\runs` (sanitized JSON, 7-day auto-cleanup) | **Artifacts → Clear History** |
| Microphone *(optional)* | Windows Privacy → Microphone | **Settings → Privacy & security → Microphone** |
| Packaging / SmartScreen | Optional PyInstaller build via `skydive_pro.spec` | Unsigned local builds trigger SmartScreen unless signed with an Authenticode cert |

## macOS 14+ *(Untested on this Windows Build Host)*

When running on Apple silicon macOS 14+, grant permissions to the actual requesting app (or packaged `SkydivePro.app`), then quit & reopen after Screen Recording:

1. **System Settings → Privacy & Security → Screen & System Audio Recording** *(for `ScreenCaptureKit` capture)*
2. **System Settings → Privacy & Security → Accessibility** *(`AXIsProcessTrusted` for `Quartz` events)*
3. **System Settings → Privacy & Security → Microphone** *(for Push-to-Talk)*
4. **Code signing:** Ad-hoc or unsigned builds lose TCC permissions after each rebuild; use a consistent signing identity or Apple Developer ID + notarization for distribution.
5. **Revoking:** Switch off all three toggles in Privacy & Security, delete the Keychain entry `skydive-pro`, and move the app to Bin.
