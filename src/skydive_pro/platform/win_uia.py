"""Windows UI Automation (UIA) bridge for modern apps (Qt, WPF, Electron, Chromium, Win11 Notepad).

Design goals:
- Zero extra third-party dependencies: uses built-in Windows .NET ``UIAutomationClient``
  via a short, timeout-bounded helper invoked with explicit HWND (no shell injection:
  passed strictly through environment variables!).
- STRICT PRIVACY: whenever ``IsPassword`` is true, NEVER reads ``Name`` or ``ValuePattern``!
  Only exports the bounding rectangle so CaptureService can paint it solid black.
- Graceful fallback: returns empty list if UIA times out or the target app exposes no tree.
- Also provides deterministic readback for non-password Edit/Document controls.
"""

from __future__ import annotations

import json
import os
import subprocess
import time

from ..models import UIElementInfo, WindowGeometry

_UIA_ENUM_SCRIPT = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = 'SilentlyContinue'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$hwnd = [IntPtr]::new([Int64]$env:SKYDIVE_UIA_HWND)
$maxN = [Int32]$env:SKYDIVE_UIA_MAX
if ($maxN -le 0) { $maxN = 60 }
$root = [System.Windows.Automation.AutomationElement]::FromHandle($hwnd)
if ($null -eq $root) { '[]'; exit 0 }
$cond = [System.Windows.Automation.Condition]::TrueCondition
$walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
$queue = New-Object System.Collections.Generic.Queue[System.Object]
$queue.Enqueue($root)
$visited = 0
$items = New-Object System.Collections.Generic.List[System.Object]
$allowed = @('Button','Edit','CheckBox','RadioButton','ComboBox','Hyperlink','MenuItem','TabItem','ListItem','Document','Text')
while ($queue.Count -gt 0 -and $visited -lt 260 -and $items.Count -lt $maxN) {
    $el = $queue.Dequeue()
    $visited++
    $c = $el.Current
    $ct = $c.ControlType.ProgrammaticName -replace '^ControlType\.', ''
    $isPw = [bool]$c.IsPassword
    $rect = $c.BoundingRectangle
    if ($el -ne $root -and -not $rect.IsEmpty -and $rect.Width -gt 4 -and $rect.Height -gt 4 -and ($isPw -or ($allowed -contains $ct))) {
        $name = ''
        $aid = ''
        if (-not $isPw) {
            if ($c.Name) { $name = [string]$c.Name; if ($name.Length -gt 90) { $name = $name.Substring(0, 90) } }
            if ($c.AutomationId) { $aid = [string]$c.AutomationId; if ($aid.Length -gt 64) { $aid = $aid.Substring(0, 64) } }
        }
        $items.Add([pscustomobject]@{
            control_type = $ct
            name = $name
            automation_id = $aid
            is_password = $isPw
            is_enabled = [bool]$c.IsEnabled
            left = [int][Math]::Round($rect.Left)
            top = [int][Math]::Round($rect.Top)
            right = [int][Math]::Round($rect.Right)
            bottom = [int][Math]::Round($rect.Bottom)
        })
    }
    $child = $walker.GetFirstChild($el)
    $siblings = 0
    while ($null -ne $child -and $siblings -lt 45) {
        $queue.Enqueue($child)
        $child = $walker.GetNextSibling($child)
        $siblings++
    }
}
$items | ConvertTo-Json -Compress -Depth 3
"""

_UIA_READBACK_SCRIPT = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = 'SilentlyContinue'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$hwnd = [IntPtr]::new([Int64]$env:SKYDIVE_UIA_HWND)
$targetName = [string]$env:SKYDIVE_UIA_TARGET
$root = [System.Windows.Automation.AutomationElement]::FromHandle($hwnd)
if ($null -eq $root) { ''; exit 0 }
$cond = New-Object System.Windows.Automation.PropertyCondition(
    [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
    [System.Windows.Automation.ControlType]::Edit
)
$edits = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $cond)
for ($i = 0; $i -lt $edits.Count; $i++) {
    $el = $edits.Item($i)
    $c = $el.Current
    if ($c.IsPassword) { continue }
    $nm = [string]$c.Name
    $aid = [string]$c.AutomationId
    if (-not $targetName -or $nm -like "*$targetName*" -or $aid -like "*$targetName*") {
        $vp = $null
        if ($el.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$vp)) {
            $val = [string]$vp.Current.Value
            if ($val.Length -gt 600) { $val = $val.Substring(0, 600) }
            Write-Output $val
            exit 0
        }
    }
}
"""


class WindowsUIAInspector:
    """Timeout-bounded, cached Windows UI Automation inspector."""

    def __init__(self, cache_ttl_s: float = 0.75, timeout_s: float = 2.5) -> None:
        self._cache_ttl = cache_ttl_s
        self._timeout = timeout_s
        self._cache: dict[int, tuple[float, list[UIElementInfo]]] = {}

    def _run_ps(self, script: str, env_updates: dict[str, str]) -> str:
        env = os.environ.copy()
        env.update(env_updates)
        creation = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", script],
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self._timeout,
                creationflags=creation,
            )
            if proc.returncode != 0:
                return ""
            return (proc.stdout or "").strip()
        except Exception:
            return ""

    def list_elements(self, geom: WindowGeometry, max_elements: int = 60, force: bool = False) -> list[UIElementInfo]:
        now = time.monotonic()
        if not force and geom.hwnd in self._cache:
            ts, cached = self._cache[geom.hwnd]
            if now - ts <= self._cache_ttl:
                return cached[:max_elements]

        raw = self._run_ps(
            _UIA_ENUM_SCRIPT,
            {"SKYDIVE_UIA_HWND": str(geom.hwnd), "SKYDIVE_UIA_MAX": str(max_elements)},
        )
        if not raw:
            return []
        try:
            parsed = json.loads(raw)
        except Exception:
            return []
        if isinstance(parsed, dict):
            parsed = [parsed]
        if not isinstance(parsed, list):
            return []

        results: list[UIElementInfo] = []
        ox, oy = geom.client_left, geom.client_top
        for idx, item in enumerate(parsed[:max_elements], start=1):
            if not isinstance(item, dict):
                continue
            x1 = int(item.get("left", 0)) - ox
            y1 = int(item.get("top", 0)) - oy
            x2 = int(item.get("right", 0)) - ox
            y2 = int(item.get("bottom", 0)) - oy
            if x2 <= x1 or y2 <= y1:
                continue
            if x2 <= 0 or y2 <= 0 or x1 >= geom.client_width or y1 >= geom.client_height:
                continue
            is_pw = bool(item.get("is_password", False))
            results.append(
                UIElementInfo(
                    element_id=idx,
                    control_type=str(item.get("control_type", "Control"))[:40],
                    name="" if is_pw else str(item.get("name", ""))[:90],
                    automation_id="" if is_pw else str(item.get("automation_id", ""))[:64],
                    is_password=is_pw,
                    is_enabled=bool(item.get("is_enabled", True)),
                    left=max(0, x1),
                    top=max(0, y1),
                    right=min(geom.client_width, x2),
                    bottom=min(geom.client_height, y2),
                )
            )

        self._cache[geom.hwnd] = (now, results)
        return results

    def read_non_password_field(self, hwnd: int, target_hint: str = "") -> str | None:
        """Read back a non-password Edit control value via UIA ValuePattern."""
        out = self._run_ps(
            _UIA_READBACK_SCRIPT,
            {"SKYDIVE_UIA_HWND": str(hwnd), "SKYDIVE_UIA_TARGET": (target_hint or "")[:80]},
        )
        return out if out != "" else None
