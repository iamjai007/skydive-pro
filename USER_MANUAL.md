# Skydive Pro — Complete User Manual

Welcome to **Skydive Pro**, your personal desktop assistant that can **see one window you choose**, **suggest one clear step**, **ask your permission**, **perform the action**, and **check that it actually worked**.

This manual is written in plain English — no coding knowledge required.

---

## 1. The 3 Windows (What Opens When You Launch?)

When you double-click **Skydive Pro** on your Desktop, you may notice up to **three** things:

| Window | What it is | Can I close it? |
|---|---|---|
| **Skydive Pro (Main Window)** | Your control center. Type or speak tasks, pick which app to control, allow or skip steps, and view History. | Closing this closes the app. |
| **Practice Window (Small dark window)** | A **safe fake sandbox** with a blank box and a local **Save** button. It lets you practice safely without touching real files or browsers. | **Yes!** Close it anytime; reopen via **Practice** (in Pro View) or **? Tutorial**. |
| **Floating Companion Pill (Tiny top pill)** | Shows live status (`Idle`, `Listening`, `Thinking`, `Working`, `Paused`, `Done`) and a quick red **Stop** button. | Hide/close via Quit; press **`Esc` twice** to stop anytime. |

---

## 2. Quick Start: Your First Run in 60 Seconds (No API Key Needed)

1. Double-click **Skydive Pro** on your Desktop.
2. You start in **Simple View** — clean, calm, and uncluttered.
3. Click **`Try Safe Demo`** (one of the starter chips under the prompt box).
4. Make sure **Target** shows **`Practice Window (Safe Sandbox)`**.
5. Click the orange **`Go`** button.
6. When the yellow approval box appears showing where it will click, press **`Allow Once`**.
7. Press **`Allow Once`** again for typing.
8. Watch it type `Hello, Founder Labs`, confirm it worked, and finish with **Save untouched (0 saves)**!

---

## 3. Simple View vs. Pro View

Click the **`Simple` / `Pro`** toggle at the top right anytime:

- **Simple View *(Default — calm & beginner friendly)*:**
  - Clean prompt box, **Talk** button, **Go** button
  - Friendly **Target** app picker & **Mode** picker
  - 3 easy starter chips (`Try Safe Demo`, `Open YouTube`, `Open Calculator`)
  - Clean preview image & plain-English **Allow Once / Skip / Stop** card
- **Pro View *(Unlocks every power feature)*:**
  - **Live (On/Off)** Gemini Live preview toggle
  - **Quick Ask** floating command bar (`Ctrl+Alt+K`)
  - **Watch (On/Off)** live auto-refreshing capture preview
  - **Mask Private** (paint black boxes over sensitive areas) & **Crop** tools
  - **Save Workflow** / **Load** reusable task library
  - **Pause**, technical frame hash / DPI readouts, and approval **Token** IDs

---

## 4. The 4 Modes Explained Simply

Choose the mode that matches what you want to do:

| Friendly Name (Simple View) | Internal Name (Pro View) | What It Does | Best For |
|---|---|---|---|
| **Safe Preview** | `Dry-run` | Shows what it *would* do; **never clicks or types**. | Testing safely |
| **Show Me** | `Guide` | Draws a glowing circle & label on your screen so *you* click. | Learning an app |
| **Work in Background** | `Background` | Types/clicks inside standard apps without moving your real mouse. | Practice Window & basic Qt/Win32 apps |
| **Control My Mouse** | `Drive` | Moves your real mouse & keyboard (enable once in **Settings**). Moving your mouse pauses it immediately! | **Chrome, Edge, Notepad, & modern apps** |

---

## 5. Free AI Setup (\$0 — No Credit Card Required)

The built-in **Offline Demo** only runs the Practice Window. To control **real apps and browsers**, open **Settings → Quick Free AI Setup** and pick **any** free option:

1. **`Gemini Free Key ($0)`** *(Recommended — fast, no card)*
   - Click the button → signs into [Google AI Studio](https://aistudio.google.com/apikey) → **Create API key**.
   - Paste it into **API Key** in **Settings** *(saved safely in Windows Credential Manager — never share keys in chat!)*.
   - Click **Save Key**, then **List Models** and **Test Synthetic Image + JSON**.
   - *Tip:* Free-tier data may be used by Google to improve models; avoid showing private passwords or banking pages.
2. **`Claim AI Pro Credits`** *(If you already pay for Google AI Pro)*
   - Opens [Google AI Studio](https://aistudio.google.com) where Pro subscribers can claim ~\$10/month in Gemini API credits.
   - *(Note: Google requires linking a billing account / small prepay deposit to activate promotional credits; promotional credits are spent first.)*
3. **`OpenRouter Free (No Card)`** *(Backup — zero card)*
   - Creates a free key at [OpenRouter](https://openrouter.ai/keys).
   - Skydive Pro automatically selects **`openrouter/free`** (auto-routes to free vision/JSON models, ~20 requests/min and ~50 requests/day).
4. **`Use Local Ollama (Unlimited & Offline)`** *(100% private)*
   - If you have Ollama installed, run once in PowerShell:
     ```powershell
     ollama pull qwen2.5vl:3b
     ```
   - Click **Use Local Ollama (Unlimited)** in Settings (leave API Key blank). Nothing leaves your computer!

---

## 6. Using Voice (Talking & Speaking Back)

- **Talking to Skydive Pro:**
  - Click **`Talk`** next to the prompt box (or turn on **Settings → Enable global hotkeys** and hold **`Ctrl+Shift+Space`** from any app).
  - Needs **either** a saved **Gemini API key** (Cloud STT) **or** your own local `whisper-server` running at `127.0.0.1:8178`.
  - If voice says *"Silent recording"*, open **Settings → Test Mic Level** and switch away from Bluetooth earbuds to your laptop/wired microphone.
  - Your spoken words appear in the prompt box first so you can check them before clicking **Go**.
- **Making Skydive Pro Speak Back Aloud (Free, No Key!):**
  - Open **Settings → Voice**, check **`Speak replies aloud using offline Windows SAPI (no API key)`**, and click **Save Settings**.

---

## 7. Opening Browsers & Doing Specific Tasks

- **Opening a website or app is instant & free (no AI key needed):**
  - `open youtube.com` · `open github.com/trending` · `open chrome` · `open edge` · `open calculator` · `open notepad`
- **Doing a task inside a browser (example: searching YouTube):**
  1. First type **`open youtube.com`** and press **Go**.
  2. In **Settings**, enable **`Allow Drive mode`** (once) and make sure your **Gemini / OpenRouter / Ollama** model is set up.
  3. Back on **Assistant**, click **`Refresh`**, select **`Chrome`** (or **`Edge`**) in **Target**, and choose mode **`Control My Mouse`**.
  4. Type: `"Click the search bar, type lofi study music, and press enter."`
  5. Click **`Allow Once`** for each step after checking the preview!

> **Good to know:** Each run focuses on **one** selected window at a time, so open the app/browser first, then select it in **Target** for in-page actions.

---

## 8. Safety Profiles & Emergency Stop

Under **Settings → Safety Profile**:

- **`Strict` *(Default — safest)*:** Automatically blocks passwords, logins/2FA, payments, sending emails/messages, deletions (like deleting a GitHub repo), shell/terminal apps, and destructive shortcuts (`Alt+F4`, `Ctrl+W`, `Ctrl+Q`).
- **`Power User (Confirm All)`:** Lets **you** perform those sensitive actions too — every sensitive step shows a bold red **`HIGH RISK`** badge and keeps **Allow Once** disabled until you manually check *"I understand this action is sensitive or irreversible"*.

**Always active in EVERY mode:**
- **`Esc` twice (`<1s`)** stops everything immediately from anywhere.
- Never requests Windows Admin / UAC elevation (elevated windows stay protected).
- Never logs API keys, passwords, or raw typed text (stored only as `[typed N chars: text]`).
- Password-manager windows (1Password, Bitwarden, KeePass, Windows Credential Manager) are automatically blacked out.
- Hard limits prevent runaway loops (10 steps, 2 unchanged frames, or 2 minutes by default).

---

## 9. History, Exports & Reusable Workflows

- **History tab** *(saved locally for 7 days automatically)*: Inspect every step, see how long it took, compare redacted before/after images (images stay in memory unless you opt into saving them in Settings), preview **Markdown** or **JSON** exports before saving, or delete runs / clear all history.
- **Reusable Workflows** *(visible in Pro View)*: Click **Save Workflow** to turn any frequent prompt into a saved preset you can reload anytime.

---

## 10. Quick Troubleshooting

| Issue | Simple Fix |
|---|---|
| **Too many buttons on screen** | Make sure the top toggle is set to **`Simple`**. |
| **Nothing happens when targeting Chrome / Edge** | Switch Mode to **`Control My Mouse` (`Drive`)** (turn on **Allow Drive mode** in **Settings** first). |
| **Preview is blank or black** | Restore the window if minimized, click **`Refresh`**, and avoid DRM/admin windows. |
| **Says "no key" at the top** | Click **Settings → Quick Free AI Setup** → **Gemini Free Key (\$0)** (or **OpenRouter Free** / **Ollama**). |
| **Voice picks up silence** | Open **Settings → Test Mic Level** and select your laptop/wired microphone instead of Bluetooth earbuds. |
| **AI changes my exact wording** | Wrap literal text in quotes: `type exact "Hello World"`. |
| **App won't open or crashed** | Check `%LOCALAPPDATA%\SkydivePro\logs\skydive.log`. |

---

## 11. Keyboard Shortcuts Cheat Sheet

| Shortcut | What It Does |
|---|---|
| **`Esc` twice** | **Emergency Stop** from anywhere |
| **`Alt+A`** | **Allow Once** (when approval box is shown) |
| **`Alt+R`** | **Skip / Reject** (when approval box is shown) |
| **`Ctrl+Alt+K`** | Open / hide **Quick Ask** bar *(when global hotkeys are ON)* |
| **`Ctrl+Shift+Space`** | Hold to **Talk** *(when global hotkeys are ON)* |

---

## 12. How to Uninstall Cleanly

1. Open **Settings → Delete Key** (removes saved API keys from Windows Credential Manager).
2. Open **History → Clear History** (or delete `%LOCALAPPDATA%\SkydivePro`).
3. Delete `Skydive Pro.lnk` from your Desktop & Start Menu, and delete the `skydive_pro` folder.
