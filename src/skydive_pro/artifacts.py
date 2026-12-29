"""Persistent sanitized run artifacts, 6-clock telemetry, retention cleanup & exports.

Guarantees (Founder Labs #22-#23 + Freefall 6-clock timing):
- Images stay strictly IN MEMORY by default unless the user opts into saving images.
- Saved JSON records contain NO API keys, NO raw typed values, NO private window titles.
- 7-day automatic retention cleanup (configurable).
- Markdown and JSON export with exact preview before writing.
- Optional image export when images were opted in / retained in memory.
- Delete single run & Clear all history.
"""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from PIL import Image

from .config import DEFAULT_RETENTION_DAYS, get_app_data_dir
from .models import RunRecord
from .privacy import redact_secrets


class ArtifactStore:
    """Manages sanitized run records on disk + ephemeral in-memory images."""

    def __init__(self, base_dir: Path | None = None, retention_days: int = DEFAULT_RETENTION_DAYS) -> None:
        self._base_dir = (base_dir or (get_app_data_dir() / "runs")).resolve()
        self._base_dir.mkdir(parents=True, exist_ok=True)
        self._retention_days = max(1, int(retention_days))
        # In-memory cache: (run_id, step_index, "before"|"after") -> PIL Image
        self._memory_images: dict[tuple[str, int, str], Image.Image] = {}
        self.cleanup_expired()

    @property
    def base_dir(self) -> Path:
        return self._base_dir

    def _run_dir(self, run_id: str) -> Path:
        safe = "".join(c for c in run_id if c.isalnum() or c in ("-", "_"))[:32]
        return self._base_dir / safe

    def cleanup_expired(self, now: float | None = None) -> int:
        """Delete runs older than ``retention_days``. Returns count removed."""
        cutoff = (time.time() if now is None else now) - (self._retention_days * 86400.0)
        removed = 0
        for child in self._base_dir.iterdir():
            if not child.is_dir():
                continue
            record_file = child / "run.json"
            try:
                ts = record_file.stat().st_mtime if record_file.exists() else child.stat().st_mtime
                if record_file.exists():
                    data = json.loads(record_file.read_text(encoding="utf-8"))
                    ts = float(data.get("started_at", ts))
                if ts < cutoff:
                    shutil.rmtree(child, ignore_errors=True)
                    removed += 1
            except Exception:
                continue
        return removed

    def store_step_images(
        self,
        run_id: str,
        step_index: int,
        before_img: Image.Image | None,
        after_img: Image.Image | None,
        save_to_disk: bool = False,
    ) -> tuple[str | None, str | None]:
        """Keep redacted crops in memory by default; save to disk only if user opted in."""
        before_rel: str | None = None
        after_rel: str | None = None
        if before_img is not None:
            self._memory_images[(run_id, step_index, "before")] = before_img.copy()
        if after_img is not None:
            self._memory_images[(run_id, step_index, "after")] = after_img.copy()

        if save_to_disk:
            rdir = self._run_dir(run_id) / "images"
            rdir.mkdir(parents=True, exist_ok=True)
            if before_img is not None:
                p = rdir / f"step_{step_index:02d}_before.png"
                before_img.save(p, format="PNG")
                before_rel = f"images/{p.name}"
            if after_img is not None:
                p = rdir / f"step_{step_index:02d}_after.png"
                after_img.save(p, format="PNG")
                after_rel = f"images/{p.name}"

        return before_rel, after_rel

    def load_step_image(self, run_id: str, step_index: int, which: str) -> Image.Image | None:
        """Load redacted before/after crop from memory first, then disk if saved."""
        mem = self._memory_images.get((run_id, step_index, which))
        if mem is not None:
            return mem
        candidate = self._run_dir(run_id) / "images" / f"step_{step_index:02d}_{which}.png"
        if candidate.exists():
            try:
                return Image.open(candidate).convert("RGB")
            except Exception:
                return None
        return None

    def save_run(self, run: RunRecord, extra_secrets: list[str] | None = None) -> Path:
        """Write a sanitized JSON record for the run."""
        rdir = self._run_dir(run.run_id)
        rdir.mkdir(parents=True, exist_ok=True)
        raw_json = run.model_dump_json(indent=2)
        safe_json = redact_secrets(raw_json, extra_secrets or ())
        out_path = rdir / "run.json"
        tmp = out_path.with_suffix(".tmp")
        tmp.write_text(safe_json, encoding="utf-8")
        tmp.replace(out_path)
        return out_path

    def list_runs(self) -> list[RunRecord]:
        runs: list[RunRecord] = []
        for child in self._base_dir.iterdir():
            rf = child / "run.json"
            if not rf.exists():
                continue
            try:
                runs.append(RunRecord.model_validate_json(rf.read_text(encoding="utf-8")))
            except Exception:
                continue
        runs.sort(key=lambda r: r.started_at, reverse=True)
        return runs

    def get_run(self, run_id: str) -> RunRecord | None:
        rf = self._run_dir(run_id) / "run.json"
        if not rf.exists():
            return None
        try:
            return RunRecord.model_validate_json(rf.read_text(encoding="utf-8"))
        except Exception:
            return None

    def delete_run(self, run_id: str) -> bool:
        keys = [k for k in self._memory_images if k[0] == run_id]
        for k in keys:
            del self._memory_images[k]
        rdir = self._run_dir(run_id)
        if rdir.exists():
            shutil.rmtree(rdir, ignore_errors=True)
            return True
        return False

    def clear_history(self) -> int:
        self._memory_images.clear()
        count = 0
        for child in list(self._base_dir.iterdir()):
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
                count += 1
        return count

    def render_export_json(self, run: RunRecord, extra_secrets: list[str] | None = None) -> str:
        """Return sanitized JSON export string for preview & writing."""
        return redact_secrets(run.model_dump_json(indent=2), extra_secrets or ())

    def render_export_markdown(self, run: RunRecord, extra_secrets: list[str] | None = None) -> str:
        """Return sanitized Markdown report including 6-clock latency summary."""
        lines = [
            f"# Skydive Pro Run Report — `{run.run_id}`",
            "",
            f"- **Task:** {run.task}",
            f"- **Provider / Model:** `{run.provider}` / `{run.model_id}`",
            f"- **Mode:** `{run.mode.value}`",
            f"- **Target App:** {run.target_app_label}",
            f"- **Destination:** {run.destination_disclosure}",
            f"- **Stop Reason:** {run.stop_reason}",
            f"- **Images Saved on Disk:** {'Yes (user opted in)' if run.images_saved else 'No (memory only)'}",
            "",
            "## Step Timeline",
            "",
            "| # | Action | Approval | Verification | Observe | Infer | Dispatch | Total |",
            "|---:|---|---|---|---:|---:|---:|---:|",
        ]
        for s in run.steps:
            ver = s.verification.verdict.value if s.verification else "-"
            lines.append(
                f"| {s.step_index} | `{s.sanitized_action}` | `{s.approval_decision}` | `{ver}` | "
                f"{s.clocks.observation_ms:.0f}ms | {s.clocks.inference_ms:.0f}ms | "
                f"{s.clocks.dispatch_ms:.0f}ms | {s.clocks.total_ms:.0f}ms |"
            )
        return redact_secrets("\n".join(lines) + "\n", extra_secrets or ())

    def export_run(
        self,
        run: RunRecord,
        dest_dir: Path,
        fmt: str = "markdown",
        include_images: bool = False,
        extra_secrets: list[str] | None = None,
    ) -> list[Path]:
        dest_dir.mkdir(parents=True, exist_ok=True)
        written: list[Path] = []
        if fmt == "json":
            p = dest_dir / f"skydive_run_{run.run_id}.json"
            p.write_text(self.render_export_json(run, extra_secrets), encoding="utf-8")
            written.append(p)
        else:
            p = dest_dir / f"skydive_run_{run.run_id}.md"
            p.write_text(self.render_export_markdown(run, extra_secrets), encoding="utf-8")
            written.append(p)
        if include_images:
            img_dir = dest_dir / f"skydive_run_{run.run_id}_images"
            img_dir.mkdir(parents=True, exist_ok=True)
            for s in run.steps:
                for which in ("before", "after"):
                    img = self.load_step_image(run.run_id, s.step_index, which)
                    if img is not None:
                        ip = img_dir / f"step_{s.step_index:02d}_{which}.png"
                        img.save(ip, format="PNG")
                        written.append(ip)
        return written
