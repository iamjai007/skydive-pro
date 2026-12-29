# First-Run Walkthrough & Verification Guide

## 1. Launch & Preview

```powershell
.\launch.ps1 --open-practice
```

1. Confirm the header shows `DRY-RUN` mode (safe default — zero OS input).
2. The **Practice Window** opens automatically with a blank **Practice field** and an untouched **Save** button.
3. Select `Skydive Pro Practice Window` in **Target Window** and click **Preview**.
4. Verify the preview shows **only** the Practice window client area (no desktop, taskbar, or controller window).
5. Try drawing a **Mask Private** box (solid black) or **Crop** box on the preview, then click **Reset Crop/Masks**.
6. Click **STOP (Esc×2)** or open the **Permissions** tab and click **Test** on **Emergency Stop**.

## 2. Run the Exact First-Run Milestone

Switch to **Settings**, select either:
- **Offline Demo (Scripted, No Key)** for an immediate key-free test, OR
- **Google Gemini (Default)** — paste your Google AI Studio key into the masked **API Key** field and click **Save Key** (stored in Windows Credential Manager; keep keys out of chat!). Click **Test Synthetic Image + JSON** to verify your model supports vision + structured output.

Then run:
1. Switch mode to **Background** (or enable **Allow Drive mode** in Settings to watch your real cursor move).
2. Enter the task:
   > `Click the blank practice field. Type Hello, Founder Labs exactly once. Verify the text and stop. Leave Save untouched.`
3. On the outgoing consent card *(for cloud providers)*, inspect the cropped image, task, and destination.
4. On the first **Single-Use Approval** card, click **Reject** first and confirm **nothing changes** in the Practice field.
5. Run again and click **Approve Once** for:
   - Step 1: Click Practice field
   - Step 2: Type `Hello, Founder Labs`
6. Confirm the field reads `Hello, Founder Labs`, **Save** remains untouched (`Save untouched · 0 saves`), and the run stops automatically with **Done**.

## 3. Inspect Sanitized Artifacts

1. Open the **Artifacts** tab and select the latest run.
2. Confirm Step 2 logs `type [typed 19 chars: text]` — **not** the raw typed text — and displays 6-clock latencies (`Observe`, `Infer`, `Total`).
3. Click **Preview & Export JSON** (or **Markdown**) and verify no API key, secret, or raw typed value appears before saving.
4. Click **Delete Run** or **Clear History** when finished.

## 4. Known Troubleshooting Fixes

- **Black/rejected preview:** Ensure the target window is visible (not minimized), not elevated/UAC, and click **Preview** again.
- **Silent voice command:** Open **Settings → Test Mic Level**; Bluetooth earbuds often route silence — pick your wired or laptop microphone.
- **Live mode greyed out:** Live mode requires Cloud Voice (Gemini) + API key. Free-tier keys are heavily rate-limited for Live.
- **Drive mode locked:** Enable **Allow Drive mode** in **Settings** and click **Save Settings**.
- **AI rephrases text:** Wrap literal text in quotes, e.g. `type exact "Hello, Founder Labs"`.
