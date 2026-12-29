"""Reusable local Smart Workflows (Beyond Skydive: save, parameterize & replay safely).

Every workflow stores ONLY sanitized task templates (never API keys or raw secrets)
and always executes through the exact same SafetyPolicy, mode isolation, and
single-use approval pipeline.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from .config import get_app_data_dir
from .models import ExecutionMode


class WorkflowTemplate(BaseModel):
    """Saved one-click task preset or user workflow."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=60)
    task_template: str = Field(min_length=1, max_length=400)
    suggested_mode: ExecutionMode = ExecutionMode.DRY_RUN
    description: str = Field(default="", max_length=160)
    builtin: bool = False


BUILTIN_WORKFLOWS: list[WorkflowTemplate] = [
    WorkflowTemplate(
        name="Practice Demo",
        task_template="Click the blank practice field. Type Hello, Founder Labs exactly once. Verify the text and stop. Leave Save untouched.",
        suggested_mode=ExecutionMode.BACKGROUND,
        description="End-to-end click, type, deterministic verify without moving your cursor",
        builtin=True,
    ),
    WorkflowTemplate(
        name="Guide: Show Field",
        task_template="Click the blank practice field. Type Hello, Founder Labs exactly once.",
        suggested_mode=ExecutionMode.GUIDE,
        description="Draws pulsing click-through Guide Ink circle on the target window",
        builtin=True,
    ),
    WorkflowTemplate(
        name="Scroll Down",
        task_template="scroll down 4",
        suggested_mode=ExecutionMode.DRY_RUN,
        description="Instant <1ms command — zero AI call, zero API cost",
        builtin=True,
    ),
    WorkflowTemplate(
        name="Open Calculator",
        task_template="open calculator",
        suggested_mode=ExecutionMode.DRY_RUN,
        description="Allowlisted instant local app launch",
        builtin=True,
    ),
    WorkflowTemplate(
        name="Open Notepad",
        task_template="open notepad",
        suggested_mode=ExecutionMode.DRY_RUN,
        description="Allowlisted instant local app launch",
        builtin=True,
    ),
]


def _safe_slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40] or "workflow"


class WorkflowStore:
    """Persists user-saved reusable workflows locally (max 30)."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (get_app_data_dir() / "workflows.json")

    def _load_user(self) -> list[WorkflowTemplate]:
        if not self._path.exists():
            return []
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(raw, list):
                return []
            out: list[WorkflowTemplate] = []
            for item in raw[:30]:
                try:
                    out.append(WorkflowTemplate.model_validate(item))
                except Exception:
                    continue
            return out
        except Exception:
            return []

    def _save_user(self, items: list[WorkflowTemplate]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps([w.model_dump(mode="json") for w in items], indent=2), encoding="utf-8")
        tmp.replace(self._path)

    def list_all(self) -> list[WorkflowTemplate]:
        return list(BUILTIN_WORKFLOWS) + self._load_user()

    def save_workflow(self, wf: WorkflowTemplate) -> tuple[bool, str]:
        items = self._load_user()
        slug = _safe_slug(wf.name)
        items = [x for x in items if _safe_slug(x.name) != slug]
        if len(items) >= 30:
            return False, "Maximum of 30 saved workflows reached"
        items.append(wf.model_copy(update={"builtin": False}))
        self._save_user(items)
        return True, f"Saved workflow '{wf.name}'"

    def delete_workflow(self, name: str) -> bool:
        slug = _safe_slug(name)
        items = self._load_user()
        filtered = [x for x in items if _safe_slug(x.name) != slug]
        if len(filtered) == len(items):
            return False
        self._save_user(filtered)
        return True
