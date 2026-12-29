"""In-app Artifacts Tab (Founder Labs #22 + Freefall 6-clock latency timeline)."""

from __future__ import annotations

import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..artifacts import ArtifactStore
from ..credentials import CredentialStore
from ..models import RunRecord
from .image_canvas import ImageCanvas


class ArtifactsTab(QWidget):
    """Run history browser with redacted before/after compare & export preview."""

    def __init__(self, *, artifacts: ArtifactStore, credentials: CredentialStore, parent=None) -> None:
        super().__init__(parent)
        self._artifacts = artifacts
        self._credentials = credentials
        self._selected_run: RunRecord | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)

        header = QHBoxLayout()
        t = QLabel("Run Artifacts & 6-Clock Telemetry")
        t.setProperty("role", "title")
        header.addWidget(t)
        header.addStretch()
        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.refresh)
        header.addWidget(refresh_btn)

        self._del_btn = QPushButton("Delete Run")
        self._del_btn.clicked.connect(self._delete_selected)
        header.addWidget(self._del_btn)

        clear_btn = QPushButton("Clear History")
        clear_btn.setProperty("role", "danger")
        clear_btn.clicked.connect(self._clear_all)
        header.addWidget(clear_btn)
        root.addLayout(header)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left: Run list
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 6, 0)
        ll.addWidget(QLabel("SAVED RUNS (7-DAY AUTO-CLEANUP)"))
        self._run_list = QListWidget()
        self._run_list.currentItemChanged.connect(self._on_run_selected)
        ll.addWidget(self._run_list)
        splitter.addWidget(left)

        # Right: Details + Step table + Before/After comparison + Export bar
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(8, 0, 0, 0)
        rl.setSpacing(8)

        self._meta_label = QLabel("Select a run to inspect its sanitized timeline.")
        self._meta_label.setProperty("role", "muted")
        self._meta_label.setWordWrap(True)
        rl.addWidget(self._meta_label)

        self._steps_table = QTableWidget(0, 7)
        self._steps_table.setHorizontalHeaderLabels(
            ["#", "Sanitized Action", "Approval", "Verify", "Observe", "Infer", "Total"]
        )
        self._steps_table.horizontalHeader().setStretchLastSection(True)
        self._steps_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._steps_table.itemSelectionChanged.connect(self._on_step_selected)
        rl.addWidget(self._steps_table, 1)

        # Redacted before/after preview
        cmp_row = QHBoxLayout()
        before_box = QFrame()
        before_box.setProperty("card", True)
        bbl = QVBoxLayout(before_box)
        bbl.setContentsMargins(6, 6, 6, 6)
        bbl.addWidget(QLabel("BEFORE (REDACTED)"))
        self._before_canvas = ImageCanvas()
        self._before_canvas.setMinimumHeight(150)
        self._before_canvas.set_placeholder("No saved before crop")
        bbl.addWidget(self._before_canvas)
        cmp_row.addWidget(before_box)

        after_box = QFrame()
        after_box.setProperty("card", True)
        abl = QVBoxLayout(after_box)
        abl.setContentsMargins(6, 6, 6, 6)
        abl.addWidget(QLabel("AFTER (REDACTED)"))
        self._after_canvas = ImageCanvas()
        self._after_canvas.setMinimumHeight(150)
        self._after_canvas.set_placeholder("No saved after crop")
        abl.addWidget(self._after_canvas)
        cmp_row.addWidget(after_box)
        rl.addLayout(cmp_row)

        exp_row = QHBoxLayout()
        self._inc_imgs = QCheckBox("Include redacted images in export")
        exp_row.addWidget(self._inc_imgs)
        exp_row.addStretch()
        md_btn = QPushButton("Preview & Export Markdown")
        md_btn.clicked.connect(lambda: self._preview_and_export("markdown"))
        exp_row.addWidget(md_btn)
        js_btn = QPushButton("Preview & Export JSON")
        js_btn.setProperty("role", "primary")
        js_btn.clicked.connect(lambda: self._preview_and_export("json"))
        exp_row.addWidget(js_btn)
        rl.addLayout(exp_row)

        splitter.addWidget(right)
        splitter.setSizes([280, 740])
        root.addWidget(splitter, 1)
        self.refresh()

    def refresh(self) -> None:
        self._run_list.clear()
        runs = self._artifacts.list_runs()
        for r in runs:
            ts = datetime.datetime.fromtimestamp(r.started_at).strftime("%Y-%m-%d %H:%M")
            item = QListWidgetItem(f"{ts} · {r.mode.value} · {r.provider}\n{r.task[:44]}")
            item.setData(Qt.ItemDataRole.UserRole, r.run_id)
            self._run_list.addItem(item)
        if runs:
            self._run_list.setCurrentRow(0)
        else:
            self._selected_run = None
            self._meta_label.setText("No saved runs yet.")
            self._steps_table.setRowCount(0)
            self._before_canvas.set_image(None)
            self._after_canvas.set_image(None)

    def _on_run_selected(self, current, _prev) -> None:
        if not current:
            return
        run_id = current.data(Qt.ItemDataRole.UserRole)
        run = self._artifacts.get_run(run_id)
        self._selected_run = run
        if not run:
            return
        ts = datetime.datetime.fromtimestamp(run.started_at).strftime("%Y-%m-%d %H:%M:%S")
        self._meta_label.setText(
            f"<b>Run {run.run_id}</b> · {ts} · Model: <code>{run.provider}:{run.model_id}</code> · "
            f"Target: {run.target_app_label} · Stop: <i>{run.stop_reason}</i>"
        )
        self._steps_table.setRowCount(len(run.steps))
        for i, s in enumerate(run.steps):
            ver = s.verification.verdict.value if s.verification else "-"
            vals = [
                str(s.step_index),
                s.sanitized_action,
                s.approval_decision,
                ver,
                f"{s.clocks.observation_ms:.0f}ms",
                f"{s.clocks.inference_ms:.0f}ms",
                f"{s.clocks.total_ms:.0f}ms",
            ]
            for c, val in enumerate(vals):
                self._steps_table.setItem(i, c, QTableWidgetItem(val))
        self._steps_table.resizeColumnsToContents()
        if run.steps:
            self._steps_table.selectRow(0)

    def _on_step_selected(self) -> None:
        if not self._selected_run:
            return
        rows = self._steps_table.selectedItems()
        if not rows:
            return
        idx = rows[0].row()
        if 0 <= idx < len(self._selected_run.steps):
            step = self._selected_run.steps[idx]
            b_img = self._artifacts.load_step_image(self._selected_run.run_id, step.step_index, "before")
            a_img = self._artifacts.load_step_image(self._selected_run.run_id, step.step_index, "after")
            self._before_canvas.set_image(b_img)
            self._after_canvas.set_image(a_img)

    def _preview_and_export(self, fmt: str) -> None:
        if not self._selected_run:
            QMessageBox.information(self, "Export", "Select a run first.")
            return
        secrets = self._credentials.all_known_secrets()
        preview_txt = (
            self._artifacts.render_export_json(self._selected_run, secrets)
            if fmt == "json"
            else self._artifacts.render_export_markdown(self._selected_run, secrets)
        )
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Export Preview ({fmt.upper()}) — Verify No Secrets Included")
        dlg.resize(680, 480)
        dl = QVBoxLayout(dlg)
        info = QLabel(
            f"Exact content to export (images included: {'YES' if self._inc_imgs.isChecked() else 'NO'}):"
        )
        info.setProperty("role", "muted")
        dl.addWidget(info)
        editor = QPlainTextEdit(preview_txt)
        editor.setReadOnly(True)
        dl.addWidget(editor, 1)
        br = QHBoxLayout()
        br.addStretch()
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(dlg.reject)
        br.addWidget(cancel)
        go = QPushButton("Save Export...")
        go.setProperty("role", "primary")
        go.clicked.connect(dlg.accept)
        br.addWidget(go)
        dl.addLayout(br)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            dest = QFileDialog.getExistingDirectory(self, "Choose Export Folder")
            if dest:
                files = self._artifacts.export_run(
                    self._selected_run,
                    Path(dest),
                    fmt=fmt,
                    include_images=self._inc_imgs.isChecked(),
                    extra_secrets=secrets,
                )
                QMessageBox.information(self, "Export Saved", f"Wrote {len(files)} file(s) to:\n{dest}")

    def _delete_selected(self) -> None:
        if not self._selected_run:
            return
        self._artifacts.delete_run(self._selected_run.run_id)
        self.refresh()

    def _clear_all(self) -> None:
        ans = QMessageBox.question(self, "Clear History", "Delete all saved run records and redacted images?")
        if ans == QMessageBox.StandardButton.Yes:
            self._artifacts.clear_history()
            self.refresh()
