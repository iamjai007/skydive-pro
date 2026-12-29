"""Dedicated Permissions & Readiness Screen (Founder Labs rule #16)."""

from __future__ import annotations

import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..artifacts import ArtifactStore
from ..config import AppSettings
from ..credentials import CredentialStore
from ..models import PermissionStatus
from ..platform.base import DesktopAdapter
from ..providers import build_provider
from ..voice import get_cached_input_devices, list_input_devices


class PermissionsTab(QWidget):
    """Shows separate statuses for Capture, Input, AI Access, Vault, Artifacts, Stop & Mic."""

    def __init__(
        self,
        *,
        adapter: DesktopAdapter,
        settings: AppSettings,
        credentials: CredentialStore,
        artifacts: ArtifactStore,
        on_test_stop=None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._adapter = adapter
        self._settings = settings
        self._credentials = credentials
        self._artifacts = artifacts
        self._on_test_stop = on_test_stop

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        top = QHBoxLayout()
        title = QLabel("Permissions & Safety Readiness")
        title.setProperty("role", "title")
        top.addWidget(title)
        top.addStretch()
        recheck_btn = QPushButton("Recheck All")
        recheck_btn.setProperty("role", "primary")
        recheck_btn.clicked.connect(self.refresh)
        top.addWidget(recheck_btn)
        root.addLayout(top)

        desc = QLabel(
            "Skydive Pro never grants permissions on your behalf and starts in safe Dry-run preview mode. "
            "If access is denied, offline preview remains available."
        )
        desc.setProperty("role", "muted")
        desc.setWordWrap(True)
        root.addWidget(desc)

        self._rows_layout = QVBoxLayout()
        self._rows_layout.setSpacing(8)
        root.addLayout(self._rows_layout)
        root.addStretch()

        self.refresh()

    def _collect_statuses(self) -> list[PermissionStatus]:
        statuses = list(self._adapter.check_permissions())

        # AI provider access status
        prov = self._settings.provider
        src = self._credentials.key_source(prov)
        if prov == "demo":
            ai_status, ai_detail = "ready", "Offline Demo model active (no key or network needed)"
        elif prov == "ollama":
            ai_status, ai_detail = "ready", f"Local Ollama server configured ({self._settings.ollama_base_url})"
        elif src != "missing":
            ai_status, ai_detail = "ready", f"{prov} key present (source: {src}, model: {self._settings.model})"
        else:
            ai_status, ai_detail = "missing", f"No API key configured for '{prov}'. Add it in Settings -> Model & Key."
        statuses.append(
            PermissionStatus(
                key="ai_access",
                title=f"AI Access ({prov})",
                status=ai_status,  # type: ignore[arg-type]
                detail=ai_detail,
                why_needed="Plans one validated JSON step and verifies visual outcomes.",
            )
        )

        # Credential storage vault
        ks = self._credentials.inspect_backend()
        statuses.append(
            PermissionStatus(
                key="credentials",
                title="Credential Storage",
                status="ready" if ks.available else "limited",
                detail=ks.detail,
                why_needed="Keeps API keys in Windows Credential Manager / Keychain instead of plaintext files.",
                can_test=False,
            )
        )

        # Artifact storage
        writable = os.access(self._artifacts.base_dir, os.W_OK)
        statuses.append(
            PermissionStatus(
                key="artifacts",
                title="Artifact Storage",
                status="ready" if writable else "denied",
                detail=f"{self._artifacts.base_dir} (7-day cleanup, images memory-only by default)",
                why_needed="Stores sanitized run history locally (no keys or raw typed values).",
                can_test=False,
            )
        )

        # Microphone availability (non-blocking cached check on startup; live refresh on Recheck)
        mics = get_cached_input_devices()
        if mics is None:
            mic_status, mic_detail = "untested", "Scanning audio devices in background (text input ready)."
        elif mics:
            mic_status, mic_detail = "ready", f"{len(mics)} input device(s) detected"
        else:
            mic_status, mic_detail = "missing", "No microphone detected (text input still works)"
        statuses.append(
            PermissionStatus(
                key="microphone",
                title="Microphone (Push-to-Talk)",
                status=mic_status,  # type: ignore[arg-type]
                detail=mic_detail,
                why_needed="Optional voice commands via Push-to-Talk (Ctrl+Shift+Space).",
                settings_target="ms-settings:privacy-microphone" if sys.platform == "win32" else None,
                can_test=False,
            )
        )
        return statuses

    def refresh(self) -> None:
        while self._rows_layout.count():
            item = self._rows_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        for st in self._collect_statuses():
            card = QFrame()
            card.setProperty("card", True)
            hl = QHBoxLayout(card)
            hl.setContentsMargins(14, 10, 14, 10)
            hl.setSpacing(12)

            badge_kind = {
                "ready": "ready",
                "limited": "warn",
                "missing": "warn",
                "untested": "info",
                "denied": "error",
            }.get(st.status, "info")
            badge = QLabel(st.status.upper())
            badge.setProperty("badge", badge_kind)
            badge.setFixedWidth(92)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            hl.addWidget(badge)

            info = QVBoxLayout()
            info.setSpacing(2)
            t = QLabel(f"<b>{st.title}</b> — <span style='color:#9AA7BF'>{st.why_needed}</span>")
            t.setWordWrap(True)
            d = QLabel(st.detail)
            d.setProperty("role", "muted")
            d.setWordWrap(True)
            info.addWidget(t)
            info.addWidget(d)
            hl.addLayout(info, 1)

            if st.can_test:
                tb = QPushButton("Test")
                tb.clicked.connect(lambda _=False, key=st.key: self._run_test(key))
                hl.addWidget(tb)
            if st.settings_target:
                ob = QPushButton("Open Settings")
                ob.clicked.connect(lambda _=False, uri=st.settings_target: self._open_settings(uri))
                hl.addWidget(ob)

            self._rows_layout.addWidget(card)

    def _run_test(self, key: str) -> None:
        if key == "emergency_stop":
            if self._on_test_stop:
                self._on_test_stop()
            QMessageBox.information(self, "Emergency Stop Test", "Emergency stop triggered safely. No inputs held.")
        elif key == "ai_access":
            try:
                prov = build_provider(self._settings, self._credentials)
                ok, msg = prov.probe_synthetic(self._settings.model if prov.provider_id != "demo" else "demo-scripted-v1")
                (QMessageBox.information if ok else QMessageBox.warning)(self, "AI Model Probe", msg)
            except Exception as exc:
                QMessageBox.warning(self, "AI Model Probe", str(exc))
        elif key == "capture":
            wins = self._adapter.list_windows()
            QMessageBox.information(self, "Capture Check", f"Detected {len(wins)} eligible window(s) for client-area capture.")
        elif key == "input":
            cx, cy = self._adapter.get_cursor_pos()
            QMessageBox.information(self, "Input Check", f"Normal-privilege adapter active. Current cursor: ({cx}, {cy}).")

    def _open_settings(self, uri: str) -> None:
        try:
            if sys.platform == "win32":
                os.startfile(uri)  # type: ignore[attr-defined]
        except Exception as exc:
            QMessageBox.warning(self, "Open Settings", f"Could not open OS settings page: {exc}")
