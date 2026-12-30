"""Main Skydive Pro Window combining Freefall UX speed with Founder Labs verification rigor."""

from __future__ import annotations

import logging
import threading
import time

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSplitter,
    QSystemTrayIcon,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..app_notes import AppNotesStore
from ..artifacts import ArtifactStore
from ..capture import CaptureService, image_change_ratio
from ..config import DEFAULT_GEMINI_MODEL, AppSettings, save_settings
from ..controller import PendingApproval, PendingConsent, RunController
from ..credentials import CredentialStore
from ..live import LiveSessionManager
from ..models import CompanionState, CropRect, ExecutionMode, MaskRect, RunRecord, StepRecord
from ..platform.base import DesktopAdapter
from ..platform.hotkeys import GlobalHotkeyMonitor
from ..providers import build_provider
from ..voice import (
    PushToTalkRecorder,
    choose_stt_backend,
    is_silent_wav,
    list_input_devices,
    transcribe_whisper_local,
    transcribe_windows_offline,
)
from ..workflows import WorkflowStore, WorkflowTemplate
from .artifacts_tab import ArtifactsTab
from .guide_overlay import GuideInkOverlay
from .image_canvas import ImageCanvas
from .overlay import CompanionOverlay
from .permissions_tab import PermissionsTab
from .practice_window import PracticeWindow
from .quick_palette import QuickAskPalette
from .settings_tab import SettingsTab
from .tutorial_dialog import TutorialDialog


def _make_tray_icon() -> QIcon:
    pix = QPixmap(32, 32)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor("#F95B34"))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(3, 3, 26, 26)
    p.setBrush(QColor("#0F1117"))
    p.drawEllipse(11, 11, 10, 10)
    p.end()
    return QIcon(pix)


class MainWindow(QMainWindow):
    """Primary desktop interface — all model calls stay strictly off the UI thread."""

    _event_sig = Signal(str, object)
    _transcript_sig = Signal(str, str)  # (kind, message)
    _hotkey_sig = Signal(str)  # "ptt_press" | "ptt_release" | "palette"
    _capture_ready_sig = Signal(object, str, bool)  # (CapturedFrame|None, msg, is_watch)
    _mics_ready_sig = Signal(object)  # list[AudioDevice]
    _ptt_state_sig = Signal(bool, str)  # (is_recording, status_msg)

    def __init__(
        self,
        *,
        adapter: DesktopAdapter,
        settings: AppSettings,
        credentials: CredentialStore,
        artifacts: ArtifactStore,
        notes: AppNotesStore,
    ) -> None:
        super().__init__()
        self.setWindowTitle("Skydive Pro — Voice & Vision Desktop Assistant")
        self.resize(1180, 790)

        self._adapter = adapter
        self._settings = settings
        self._credentials = credentials
        self._artifacts = artifacts
        self._notes = notes
        self._workflows = WorkflowStore()
        self._pending_approval_expires_at: float | None = None
        self._pending_approval_base_html = ""
        self._crop = CropRect()
        self._masks: list[MaskRect] = []
        try:
            init_mode = ExecutionMode(self._settings.default_mode)
        except Exception:
            init_mode = ExecutionMode.DRY_RUN
        if init_mode == ExecutionMode.DRIVE and not self._settings.allow_drive_mode:
            init_mode = ExecutionMode.BACKGROUND
        self._mode = init_mode
        self._practice_win: PracticeWindow | None = None
        self._ptt = PushToTalkRecorder()
        self._live = LiveSessionManager(settings, credentials)
        self._preview_capture = CaptureService(adapter)

        self._controller = RunController(
            adapter=adapter,
            settings=settings,
            credentials=credentials,
            artifacts=artifacts,
            notes=notes,
            on_event=lambda et, payload: self._event_sig.emit(et, payload),
        )
        self._event_sig.connect(self._handle_controller_event)
        self._transcript_sig.connect(self._handle_voice_result)

        self._overlay = CompanionOverlay(on_stop_clicked=self._trigger_stop)
        if self._settings.companion_enabled:
            self._overlay.show()

        self._guide_overlay = GuideInkOverlay()
        self._palette = QuickAskPalette()
        self._palette.submitted.connect(self._on_palette_submitted)
        self._last_watch_img = None
        self._capture_busy = threading.Event()
        self._ptt_busy = threading.Event()
        self._capture_ready_sig.connect(self._on_capture_ready)
        self._mics_ready_sig.connect(self._on_mics_ready)
        self._ptt_state_sig.connect(self._on_ptt_state)
        self._watch_timer = QTimer(self)
        self._watch_timer.setInterval(self._settings.watch_interval_ms)
        self._watch_timer.timeout.connect(self._watch_tick)

        self._approval_timer = QTimer(self)
        self._approval_timer.setInterval(500)
        self._approval_timer.timeout.connect(self._tick_approval_countdown)

        self._ptt_auto_timer = QTimer(self)
        self._ptt_auto_timer.setInterval(200)
        self._ptt_auto_timer.timeout.connect(self._check_ptt_auto_stop)

        self._hotkeys = GlobalHotkeyMonitor()
        self._hotkeys.configure(self._settings.ptt_hotkey, self._settings.palette_hotkey)
        self._hotkey_sig.connect(self._on_global_hotkey)
        if self._settings.global_hotkeys_enabled:
            self._hotkeys.start(
                on_ptt_press=lambda: self._hotkey_sig.emit("ptt_press"),
                on_ptt_release=lambda: self._hotkey_sig.emit("ptt_release"),
                on_palette_toggle=lambda: self._hotkey_sig.emit("palette"),
            )

        self._tray: QSystemTrayIcon | None = None
        self._controller.enable_emergency_stop()
        self._build_ui()
        self._setup_tray()
        self._refresh_windows()
        self._sync_status_badges()
        # Scan audio devices asynchronously so PortAudio never stalls startup
        QTimer.singleShot(200, lambda: threading.Thread(target=self._scan_mics_bg, name="skydive-mic-scan", daemon=True).start())
        if self._settings.show_tutorial_on_startup:
            QTimer.singleShot(650, self._open_tutorial)

    def _build_ui(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # --- Top Header Bar ---
        hdr = QHBoxLayout()
        brand = QLabel("Skydive Pro")
        brand.setStyleSheet("font-size: 20px; font-weight: 800; color: #FFFFFF;")
        hdr.addWidget(brand)

        self._provider_badge = QLabel("")
        self._provider_badge.setProperty("badge", "info")
        hdr.addWidget(self._provider_badge)

        self._mode_badge = QLabel("DRY-RUN")
        self._mode_badge.setProperty("badge", "ready")
        hdr.addWidget(self._mode_badge)

        hdr.addStretch()

        free_btn = QPushButton("Free AI Setup")
        free_btn.setToolTip("Set up $0 Gemini Free Tier, AI Pro credits, OpenRouter openrouter/free, or Local Ollama")
        free_btn.clicked.connect(lambda: self._tabs.setCurrentWidget(self._settings_tab))
        self._free_btn = free_btn
        hdr.addWidget(free_btn)

        self._view_toggle_btn = QPushButton("Simple View")
        self._view_toggle_btn.setCheckable(True)
        self._view_toggle_btn.setChecked(not self._settings.simple_ui_mode)
        self._view_toggle_btn.setToolTip("Switch between calm Simple View and full Pro View (all power controls)")
        self._view_toggle_btn.clicked.connect(self._toggle_ui_complexity)
        hdr.addWidget(self._view_toggle_btn)

        tut_btn = QPushButton("? Manual")
        tut_btn.setToolTip("Open the 5-step Quick Start Tutorial explaining all windows, modes, and free AI options")
        tut_btn.clicked.connect(self._open_tutorial)
        hdr.addWidget(tut_btn)

        self._live_btn = QPushButton("Live (Off)")
        self._live_btn.setCheckable(True)
        self._live_btn.clicked.connect(self._toggle_live)
        hdr.addWidget(self._live_btn)

        quick_btn = QPushButton("Quick Ask")
        quick_btn.clicked.connect(lambda: self._palette.popup(self._mode))
        self._quick_btn = quick_btn
        hdr.addWidget(quick_btn)

        practice_btn = QPushButton("Open Practice Window")
        practice_btn.clicked.connect(self._open_practice_window)
        self._practice_btn = practice_btn
        hdr.addWidget(practice_btn)

        pause_btn = QPushButton("Pause")
        pause_btn.clicked.connect(self._toggle_pause)
        self._pause_btn = pause_btn
        hdr.addWidget(pause_btn)

        stop_btn = QPushButton("STOP")
        stop_btn.setToolTip("Emergency Stop — or press Esc twice anytime")
        stop_btn.setProperty("role", "danger")
        stop_btn.clicked.connect(self._trigger_stop)
        hdr.addWidget(stop_btn)
        root.addLayout(hdr)

        # --- Main Tabs ---
        self._tabs = QTabWidget()
        self._tabs.addTab(self._build_workspace_tab(), "Assistant")
        self._permissions_tab = PermissionsTab(
            adapter=self._adapter,
            settings=self._settings,
            credentials=self._credentials,
            artifacts=self._artifacts,
            on_test_stop=self._trigger_stop,
        )
        self._tabs.addTab(self._permissions_tab, "Safety")
        self._artifacts_tab = ArtifactsTab(artifacts=self._artifacts, credentials=self._credentials)
        self._tabs.addTab(self._artifacts_tab, "History")
        self._settings_tab = SettingsTab(
            settings=self._settings,
            credentials=self._credentials,
            notes=self._notes,
            on_settings_changed=self._on_settings_changed,
        )
        self._tabs.addTab(self._settings_tab, "Settings")
        root.addWidget(self._tabs, 1)

        self._status_bar_lbl = QLabel("Ready · Starts in Safe Preview mode · Press Esc twice anytime to stop")
        self._status_bar_lbl.setProperty("role", "muted")
        root.addWidget(self._status_bar_lbl)
        self.setCentralWidget(central)
        self._apply_ui_complexity()

    def _build_workspace_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)

        # Task bar + Voice button
        task_card = QFrame()
        task_card.setProperty("card", True)
        tl = QVBoxLayout(task_card)
        tl.setContentsMargins(12, 10, 12, 10)
        tl.setSpacing(8)

        r1 = QHBoxLayout()
        self._task_input = QLineEdit()
        self._task_input.setPlaceholderText(
            'What should Skydive Pro do? e.g. "open calculator" or "Try Safe Demo"'
        )
        self._task_input.setMinimumHeight(42)
        self._task_input.setStyleSheet("font-size: 14px;")
        self._task_input.returnPressed.connect(self._start_run)
        r1.addWidget(self._task_input, 1)

        self._ptt_btn = QPushButton("Talk")
        self._ptt_btn.setMinimumHeight(42)
        self._ptt_btn.setToolTip("Speak a command (auto-uses Gemini key, local Whisper, or Windows Offline Speech)")
        self._ptt_btn.clicked.connect(self._toggle_voice_ptt)
        r1.addWidget(self._ptt_btn)

        self._run_btn = QPushButton("Go")
        self._run_btn.setProperty("role", "primary")
        self._run_btn.setMinimumHeight(42)
        self._run_btn.setMinimumWidth(84)
        self._run_btn.clicked.connect(self._start_run)
        r1.addWidget(self._run_btn)
        tl.addLayout(r1)

        # Mode switcher + Window picker
        r2 = QHBoxLayout()
        r2.addWidget(QLabel("Mode:"))
        self._mode_group = QButtonGroup(self)
        self._mode_btns: dict[ExecutionMode, QPushButton] = {}
        for m, label in (
            (ExecutionMode.DRY_RUN, "Safe Preview"),
            (ExecutionMode.GUIDE, "Show Me"),
            (ExecutionMode.BACKGROUND, "Background"),
            (ExecutionMode.DRIVE, "Control Mouse"),
        ):
            b = QPushButton(label)
            b.setProperty("role", "mode")
            b.setCheckable(True)
            b.setChecked(m == self._mode)
            b.clicked.connect(lambda _=False, mode=m: self._select_mode(mode))
            self._mode_group.addButton(b)
            self._mode_btns[m] = b
            r2.addWidget(b)

        r2.addSpacing(10)
        r2.addWidget(QLabel("Target:"))
        self._win_combo = QComboBox()
        r2.addWidget(self._win_combo, 1)

        ref_btn = QPushButton("Refresh")
        ref_btn.clicked.connect(self._refresh_windows)
        r2.addWidget(ref_btn)

        prev_btn = QPushButton("Preview")
        prev_btn.clicked.connect(self._preview_selected_window)
        self._prev_btn = prev_btn
        r2.addWidget(prev_btn)

        self._watch_btn = QPushButton("Watch (Off)")
        self._watch_btn.setCheckable(True)
        self._watch_btn.clicked.connect(self._toggle_watch)
        r2.addWidget(self._watch_btn)
        tl.addLayout(r2)

        # Row 3: Quick-Start Preset Pills & Reusable Workflows
        r3 = QHBoxLayout()
        r3.setSpacing(6)
        ql = QLabel("Try:")
        ql.setProperty("role", "muted")
        r3.addWidget(ql)
        self._preset_pills: list[QPushButton] = []
        for idx_p, wf in enumerate(self._workflows.list_all()[:5]):
            pill = QPushButton(wf.name)
            pill.setStyleSheet(
                "QPushButton { background: #131826; border: 1px solid #2A3248; border-radius: 11px; "
                "padding: 3px 10px; font-size: 11px; color: #C5D0E4; }"
                "QPushButton:hover { border-color: #F95B34; color: #FFFFFF; background: #1B2133; }"
            )
            pill.setToolTip(wf.description)
            pill.clicked.connect(lambda _=False, w=wf: self._apply_workflow(w))
            r3.addWidget(pill)
            self._preset_pills.append(pill)
        r3.addStretch()
        self._hands_free_btn = QPushButton("")
        self._hands_free_btn.setCheckable(True)
        self._hands_free_btn.setChecked(self._settings.auto_approve_safe_steps)
        self._hands_free_btn.setToolTip(
            "Hands-Free auto-runs safe everyday steps without asking each time. "
            "Sensitive actions (delete, send, pay, passwords, shortcuts) ALWAYS ask."
        )
        self._hands_free_btn.clicked.connect(self._toggle_hands_free)
        self._sync_hands_free_button()
        r3.addWidget(self._hands_free_btn)
        self._wf_combo = QComboBox()
        self._wf_combo.setMinimumWidth(145)
        self._wf_combo.setToolTip("Saved reusable workflows")
        self._refresh_workflow_combo()
        r3.addWidget(self._wf_combo)
        run_wf_btn = QPushButton("Load")
        run_wf_btn.clicked.connect(self._load_selected_workflow)
        self._load_wf_btn = run_wf_btn
        r3.addWidget(run_wf_btn)
        save_wf_btn = QPushButton("Save Workflow")
        save_wf_btn.clicked.connect(self._save_current_as_workflow)
        self._save_wf_btn = save_wf_btn
        r3.addWidget(save_wf_btn)
        tl.addLayout(r3)
        lay.addWidget(task_card)

        # Split: Capture Preview (left) + Approval/Consent/History (right)
        splitter = QSplitter(Qt.Orientation.Horizontal)

        left = QFrame()
        left.setProperty("card", True)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(10, 10, 10, 10)
        ll.setSpacing(6)

        tools = QHBoxLayout()
        tools.addWidget(QLabel("SELECTED WINDOW PREVIEW"))
        tools.addStretch()
        self._draw_none = QPushButton("View")
        self._draw_none.clicked.connect(lambda: self._canvas.set_draw_mode("none"))
        tools.addWidget(self._draw_none)
        self._draw_mask = QPushButton("Mask Private")
        self._draw_mask.clicked.connect(lambda: self._canvas.set_draw_mode("mask"))
        tools.addWidget(self._draw_mask)
        self._draw_crop = QPushButton("Crop")
        self._draw_crop.clicked.connect(lambda: self._canvas.set_draw_mode("crop"))
        tools.addWidget(self._draw_crop)
        clr_mk = QPushButton("Reset")
        clr_mk.clicked.connect(self._reset_crop_masks)
        self._reset_mk_btn = clr_mk
        tools.addWidget(clr_mk)
        ll.addLayout(tools)

        self._canvas = ImageCanvas()
        self._canvas.mask_added.connect(self._on_mask_added)
        self._canvas.crop_changed.connect(self._on_crop_changed)
        ll.addWidget(self._canvas, 1)

        self._capture_info = QLabel("Never uploads full desktop — client-area capture + redaction masks only.")
        self._capture_info.setProperty("role", "muted")
        ll.addWidget(self._capture_info)
        splitter.addWidget(left)

        # Right panel: Consent card + Approval card + Live Step Feed
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(8, 0, 0, 0)
        rl.setSpacing(10)

        # Outgoing Consent Banner
        self._consent_card = QFrame()
        self._consent_card.setProperty("alert", "consent")
        self._consent_card.setVisible(False)
        cl = QVBoxLayout(self._consent_card)
        cl.addWidget(QLabel("<b>OUTGOING IMAGE CONSENT REQUIRED</b>"))
        self._consent_text = QLabel("")
        self._consent_text.setWordWrap(True)
        cl.addWidget(self._consent_text)
        cb = QHBoxLayout()
        allow_c = QPushButton("Send Approved Crop")
        allow_c.setProperty("role", "approve")
        allow_c.clicked.connect(lambda: self._answer_consent(True))
        cb.addWidget(allow_c)
        deny_c = QPushButton("Cancel Request")
        deny_c.clicked.connect(lambda: self._answer_consent(False))
        cb.addWidget(deny_c)
        cl.addLayout(cb)
        rl.addWidget(self._consent_card)

        # Action-Bound Single-Use Approval Card
        self._approval_card = QFrame()
        self._approval_card.setProperty("alert", "approval")
        self._approval_card.setVisible(False)
        al = QVBoxLayout(self._approval_card)
        ah = QHBoxLayout()
        ah.addWidget(QLabel("<b>PROPOSED ACTION — SINGLE-USE APPROVAL</b>"))
        ah.addStretch()
        self._approval_risk_badge = QLabel("LOW RISK")
        self._approval_risk_badge.setProperty("badge", "warn")
        ah.addWidget(self._approval_risk_badge)
        self._approval_countdown_lbl = QLabel("")
        self._approval_countdown_lbl.setProperty("badge", "info")
        ah.addWidget(self._approval_countdown_lbl)
        al.addLayout(ah)
        self._approval_detail = QLabel("")
        self._approval_detail.setWordWrap(True)
        al.addWidget(self._approval_detail)
        self._high_risk_ack = QCheckBox("I understand this action is sensitive or irreversible — allow this single step")
        self._high_risk_ack.setVisible(False)
        self._high_risk_ack.setStyleSheet("color: #FCA5A5; font-weight: 600;")
        self._high_risk_ack.toggled.connect(lambda checked: self._approve_btn.setEnabled(checked or not self._high_risk_ack.isVisible()))
        al.addWidget(self._high_risk_ack)
        ab = QHBoxLayout()
        ok_b = QPushButton("Approve Once (Alt+A)")
        ok_b.setProperty("role", "approve")
        ok_b.setShortcut("Alt+A")
        ok_b.clicked.connect(lambda: self._answer_approval("approved"))
        self._approve_btn = ok_b
        ab.addWidget(ok_b)
        rej_b = QPushButton("Reject (Alt+R)")
        rej_b.setShortcut("Alt+R")
        rej_b.clicked.connect(lambda: self._answer_approval("rejected"))
        ab.addWidget(rej_b)
        can_b = QPushButton("Cancel Run")
        can_b.setProperty("role", "danger")
        can_b.clicked.connect(lambda: self._answer_approval("cancelled"))
        ab.addWidget(can_b)
        al.addLayout(ab)
        rl.addWidget(self._approval_card)

        # Live feed card
        feed_card = QFrame()
        feed_card.setProperty("card", True)
        fl = QVBoxLayout(feed_card)
        fl.addWidget(QLabel("LIVE STEP FEED & HISTORY"))
        self._feed_list = QListWidget()
        fl.addWidget(self._feed_list, 1)
        rl.addWidget(feed_card, 1)

        splitter.addWidget(right)
        splitter.setSizes([640, 480])
        lay.addWidget(splitter, 1)
        return page

    def _toggle_ui_complexity(self) -> None:
        is_pro = self._view_toggle_btn.isChecked()
        self._settings.simple_ui_mode = not is_pro
        save_settings(self._settings)
        self._apply_ui_complexity()

    def _apply_ui_complexity(self) -> None:
        is_simple = bool(self._settings.simple_ui_mode)
        self._view_toggle_btn.setText("Simple View" if is_simple else "Pro View")
        self._view_toggle_btn.setChecked(not is_simple)
        # Hide advanced power controls in Simple View so the interface stays calm & friendly
        for w in (
            self._free_btn,
            self._live_btn,
            self._quick_btn,
            self._practice_btn,
            self._pause_btn,
            self._mode_badge,
            self._prev_btn,
            self._watch_btn,
            self._wf_combo,
            self._load_wf_btn,
            self._save_wf_btn,
            self._draw_none,
            self._draw_mask,
            self._draw_crop,
            self._reset_mk_btn,
        ):
            w.setVisible(not is_simple)
        # Show first 3 friendly starter chips in Simple View, all 5 in Pro View
        for i, pill in enumerate(self._preset_pills):
            pill.setVisible((not is_simple) or i in (0, 1, 3))
        if is_simple:
            self._capture_info.setText("Only the selected window is visible to Skydive Pro.")

    def _open_tutorial(self) -> None:
        def _try_demo() -> None:
            self._tabs.setCurrentIndex(0)
            self._open_practice_window()
            matches = [w for w in self._workflows.list_all() if w.name == "Practice Demo"]
            if matches:
                self._apply_workflow(matches[0])

        def _open_free() -> None:
            self._tabs.setCurrentWidget(self._settings_tab)

        def _save_pref(checked: bool) -> None:
            self._settings.show_tutorial_on_startup = bool(checked)
            save_settings(self._settings)

        dlg = TutorialDialog(
            show_on_startup=self._settings.show_tutorial_on_startup,
            on_try_demo=_try_demo,
            on_open_free_setup=_open_free,
            on_startup_pref_changed=_save_pref,
            parent=self,
        )
        dlg.exec()

    def _refresh_workflow_combo(self) -> None:
        self._wf_combo.clear()
        for wf in self._workflows.list_all():
            self._wf_combo.addItem(wf.name, wf)

    def _apply_workflow(self, wf: WorkflowTemplate) -> None:
        self._task_input.setText(wf.task_template)
        target_mode = wf.suggested_mode
        if target_mode == ExecutionMode.DRIVE and not self._settings.allow_drive_mode:
            target_mode = ExecutionMode.BACKGROUND
        self._mode = target_mode
        if target_mode in self._mode_btns:
            self._mode_btns[target_mode].setChecked(True)
        self._sync_status_badges()
        self._status_bar_lbl.setText(f"Loaded workflow '{wf.name}' ({target_mode.value}) — press Run Task to execute.")

    def _load_selected_workflow(self) -> None:
        wf = self._wf_combo.currentData()
        if isinstance(wf, WorkflowTemplate):
            self._apply_workflow(wf)

    def _save_current_as_workflow(self) -> None:
        task = self._task_input.text().strip()
        if not task:
            self._status_bar_lbl.setText("Enter a task first before saving as a workflow.")
            return
        name = task[:32].strip()
        ok, msg = self._workflows.save_workflow(
            WorkflowTemplate(name=name, task_template=task, suggested_mode=self._mode, description="User-saved workflow")
        )
        self._refresh_workflow_combo()
        self._status_bar_lbl.setText(msg if ok else f"Workflow save error: {msg}")

    def _tick_approval_countdown(self) -> None:
        if self._pending_approval_expires_at is None:
            self._approval_timer.stop()
            return
        rem = int(max(0.0, self._pending_approval_expires_at - time.time()))
        self._approval_countdown_lbl.setText(f"{rem}s left")
        if rem <= 0:
            self._approval_timer.stop()
            self._answer_approval("cancelled")

    def _sync_status_badges(self) -> None:
        if self._settings.provider == "demo":
            self._provider_badge.setText("FREE DEMO · Ready")
            self._provider_badge.setProperty("badge", "ready")
        elif self._settings.provider == "ollama":
            self._provider_badge.setText(f"LOCAL · {self._settings.model}")
            self._provider_badge.setProperty("badge", "info")
        else:
            key_src = self._credentials.key_source(self._settings.provider)
            suffix = " (add key)" if key_src == "missing" else ""
            self._provider_badge.setText(f"{self._settings.provider.upper()} · {self._settings.model}{suffix}")
            self._provider_badge.setProperty("badge", "warn" if key_src == "missing" else "info")
        self._provider_badge.style().polish(self._provider_badge)
        self._mode_badge.setText(self._mode.value.upper())
        badge_map = {
            ExecutionMode.DRY_RUN: "ready",
            ExecutionMode.GUIDE: "info",
            ExecutionMode.BACKGROUND: "warn",
            ExecutionMode.DRIVE: "error",
        }
        self._mode_badge.setProperty("badge", badge_map.get(self._mode, "info"))
        self._mode_badge.style().polish(self._mode_badge)

    def _toggle_hands_free(self) -> None:
        self._settings.auto_approve_safe_steps = bool(self._hands_free_btn.isChecked())
        save_settings(self._settings)
        self._sync_hands_free_button()
        state_txt = (
            "ON (safe steps run automatically; high-risk still asks)"
            if self._settings.auto_approve_safe_steps
            else "OFF (manual approval on every step)"
        )
        self._status_bar_lbl.setText(f"Hands-Free: {state_txt}")

    def _sync_hands_free_button(self) -> None:
        on = bool(self._settings.auto_approve_safe_steps)
        self._hands_free_btn.setChecked(on)
        self._hands_free_btn.setText("Hands-Free: On" if on else "Hands-Free: Off")
        color = "#22C55E" if on else "#94A3B8"
        border = "#1F6E43" if on else "#2A3248"
        self._hands_free_btn.setStyleSheet(
            f"QPushButton {{ background: #131826; border: 1px solid {border}; border-radius: 11px; "
            f"padding: 3px 10px; font-size: 11px; font-weight: 600; color: {color}; }}"
            "QPushButton:hover { border-color: #F95B34; color: #FFFFFF; }"
        )

    def _on_settings_changed(self) -> None:
        self._sync_status_badges()
        self._sync_hands_free_button()
        self._permissions_tab.refresh()
        self._hotkeys.configure(self._settings.ptt_hotkey, self._settings.palette_hotkey)
        if self._settings.global_hotkeys_enabled:
            self._hotkeys.start(
                on_ptt_press=lambda: self._hotkey_sig.emit("ptt_press"),
                on_ptt_release=lambda: self._hotkey_sig.emit("ptt_release"),
                on_palette_toggle=lambda: self._hotkey_sig.emit("palette"),
            )
        else:
            self._hotkeys.stop()

    def _scan_mics_bg(self) -> None:
        devs = list_input_devices(force_refresh=True)
        self._mics_ready_sig.emit(devs)

    def _on_mics_ready(self, devs: list) -> None:
        self._settings_tab.populate_mics_async(devs)
        self._permissions_tab.refresh()

    def _setup_tray(self) -> None:
        if not self._settings.tray_enabled or not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(_make_tray_icon(), self)
        tray.setToolTip("Skydive Pro — Esc×2 Stop · Ctrl+Alt+K Quick Ask")
        menu = QMenu()
        a_open = QAction("Show Skydive Pro", self)
        a_open.triggered.connect(lambda: (self.showNormal(), self.raise_(), self.activateWindow()))
        a_pal = QAction("Quick Ask (Ctrl+Alt+K)", self)
        a_pal.triggered.connect(lambda: self._palette.popup(self._mode))
        a_prac = QAction("Open Practice Window", self)
        a_prac.triggered.connect(self._open_practice_window)
        a_stop = QAction("EMERGENCY STOP (Esc×2)", self)
        a_stop.triggered.connect(self._trigger_stop)
        a_quit = QAction("Quit", self)
        a_quit.triggered.connect(self.close)
        for act in (a_open, a_pal, a_prac):
            menu.addAction(act)
        menu.addSeparator()
        menu.addAction(a_stop)
        menu.addAction(a_quit)
        tray.setContextMenu(menu)
        tray.activated.connect(lambda reason: self._palette.popup(self._mode) if reason == QSystemTrayIcon.ActivationReason.DoubleClick else None)
        tray.show()
        self._tray = tray

    def _on_global_hotkey(self, kind: str) -> None:
        if kind == "palette":
            if self._palette.isVisible():
                self._palette.hide()
            else:
                self._palette.popup(self._mode)
        elif kind == "ptt_press" and not self._ptt.is_recording:
            self._toggle_voice_ptt()
        elif kind == "ptt_release" and self._ptt.is_recording:
            self._toggle_voice_ptt()

    def _on_palette_submitted(self, task_text: str, _mode_val: str) -> None:
        self._task_input.setText(task_text)
        self._start_run()

    def _toggle_watch(self) -> None:
        if self._watch_btn.isChecked():
            self._last_watch_img = None
            self._watch_timer.start()
            self._watch_btn.setText("Watch (On)")
            self._status_bar_lbl.setText("Live change-gated preview watch active")
        else:
            self._watch_timer.stop()
            self._watch_btn.setText("Watch (Off)")
            self._status_bar_lbl.setText("Live preview watch paused")

    def _watch_tick(self) -> None:
        if self._controller.is_running:
            return
        hwnd = self._win_combo.currentData()
        if not hwnd:
            return
        self._request_capture_async(int(hwnd), is_watch=True)

    def _request_capture_async(self, hwnd: int, is_watch: bool) -> None:
        """Perform PrintWindow capture off the UI thread so Qt never becomes 'Not Responding'."""
        if self._capture_busy.is_set():
            return
        self._capture_busy.set()
        crop = self._crop
        masks = list(self._masks)
        hide_pms = self._settings.hide_password_managers

        def _work() -> None:
            try:
                frame, msg = self._preview_capture.capture(
                    hwnd,
                    crop=crop,
                    masks=masks,
                    hide_password_managers=hide_pms,
                    include_elements=False,
                    scan_uia_passwords=False,  # Fast Win32 child scan; UIA runs during RunController tasks!
                )
                self._capture_ready_sig.emit(frame, msg, is_watch)
            except Exception as exc:
                self._capture_ready_sig.emit(None, f"Capture failed: {type(exc).__name__}", is_watch)
            finally:
                self._capture_busy.clear()

        threading.Thread(target=_work, name="skydive-preview-cap", daemon=True).start()

    def _on_capture_ready(self, frame, msg: str, is_watch: bool) -> None:
        if frame is None:
            if not is_watch or "password manager" in msg.lower():
                self._canvas.set_image(None)
                self._canvas.set_placeholder(msg)
                self._capture_info.setText(msg)
            return
        if is_watch:
            if self._last_watch_img is not None and image_change_ratio(self._last_watch_img, frame.outgoing_image) < 0.002:
                return
            self._last_watch_img = frame.outgoing_image
            self._canvas.set_image(frame.raw_image)
            self._canvas.set_masks(self._masks)
            self._canvas.set_crop(self._crop)
            self._capture_info.setText(
                f"WATCH · {frame.geometry.client_width}×{frame.geometry.client_height}px · "
                f"hash {frame.frame_hash[:10]} ({frame.observation_ms:.0f}ms)"
            )
            return
        self._canvas.set_image(frame.raw_image)
        self._canvas.set_masks(self._masks)
        self._canvas.set_crop(self._crop)
        self._canvas.set_click_marker(None, None)
        if self._settings.simple_ui_mode:
            self._capture_info.setText(f"Previewing: {self._win_combo.currentText() or 'Selected window'}")
        else:
            self._capture_info.setText(
                f"Captured {frame.geometry.client_width}×{frame.geometry.client_height}px · "
                f"DPI {frame.geometry.dpi_scale:.2f}x · {frame.password_boxes_masked} pw box(es) masked · "
                f"hash {frame.frame_hash[:10]} ({frame.observation_ms:.0f}ms)"
            )

    def _select_mode(self, mode: ExecutionMode) -> None:
        if mode == ExecutionMode.DRIVE and not self._settings.allow_drive_mode:
            QMessageBox.information(
                self,
                "Drive Mode Locked",
                "Turn on 'Allow Drive mode' in Settings first before switching to Drive mode.",
            )
            self._mode_btns[self._mode].setChecked(True)
            return
        self._mode = mode
        self._sync_status_badges()
        self._status_bar_lbl.setText(f"Mode switched to {mode.value}")

    def _open_practice_window(self) -> None:
        if self._practice_win is None:
            self._practice_win = PracticeWindow()
            self._controller.verifier.set_deterministic_reader(self._practice_win.read_practice_field)
        self._practice_win.show()
        self._practice_win.raise_()
        self._practice_win.activateWindow()
        self._refresh_windows()
        QTimer.singleShot(250, self._refresh_and_preview_practice)

    def _refresh_and_preview_practice(self) -> None:
        self._refresh_windows()
        if self._practice_win is not None:
            pw_hwnd = int(self._practice_win.winId())
            idx = self._win_combo.findData(pw_hwnd)
            if idx >= 0:
                self._win_combo.setCurrentIndex(idx)
        self._preview_selected_window()

    def _refresh_windows(self) -> None:
        prev_hwnd = self._win_combo.currentData()
        self._win_combo.clear()
        windows = self._adapter.list_windows()
        for w in windows:
            if w.is_practice_window:
                label = "Practice Window (Safe Sandbox)"
            elif w.is_elevated:
                label = f"{w.process_name.removesuffix('.exe')} — {w.title[:36]} (Admin — protected)"
            else:
                clean_app = w.process_name.removesuffix(".exe").title()
                short_t = w.title[:38]
                label = f"{clean_app} — {short_t}" if short_t else clean_app
            self._win_combo.addItem(label, w.hwnd)
        if prev_hwnd is not None:
            idx = self._win_combo.findData(prev_hwnd)
            if idx >= 0:
                self._win_combo.setCurrentIndex(idx)

    def _preview_selected_window(self) -> None:
        hwnd = self._win_combo.currentData()
        if not hwnd:
            return
        self._capture_info.setText("Capturing window client area...")
        self._request_capture_async(int(hwnd), is_watch=False)

    def _on_mask_added(self, mr: MaskRect) -> None:
        self._masks.append(mr)
        self._status_bar_lbl.setText(f"Added redaction mask ({len(self._masks)} total)")

    def _on_crop_changed(self, cr: CropRect) -> None:
        self._crop = cr
        self._status_bar_lbl.setText("Updated local outgoing crop region")

    def _reset_crop_masks(self) -> None:
        self._crop = CropRect()
        self._masks.clear()
        self._canvas.set_crop(self._crop)
        self._canvas.set_masks([])
        self._canvas.set_click_marker(None, None)
        self._canvas.set_guide_annotation(None)
        self._status_bar_lbl.setText("Reset crop and redaction masks")

    def _start_run(self) -> None:
        hwnd = self._win_combo.currentData()
        if not hwnd:
            self._refresh_windows()
            if self._win_combo.count() > 0:
                self._win_combo.setCurrentIndex(0)
                hwnd = self._win_combo.currentData()
        if not hwnd:
            QMessageBox.information(self, "Target Window", "Open Practice Window or select a target window first.")
            return
        task = self._task_input.text().strip()
        if not task:
            return
        self._canvas.set_click_marker(None, None)
        self._canvas.set_guide_annotation(None)
        ok, msg = self._controller.start_run(
            hwnd=int(hwnd),
            task=task,
            mode=self._mode,
            crop=self._crop,
            masks=self._masks,
        )
        if not ok:
            QMessageBox.warning(self, "Cannot Start Run", msg)

    def _toggle_pause(self) -> None:
        if self._pause_btn.text() == "Pause":
            self._controller.pause()
            self._pause_btn.setText("Resume")
        else:
            self._controller.resume()
            self._pause_btn.setText("Pause")

    def _trigger_stop(self) -> None:
        self._controller.emergency_stop("Stopped by user")
        self._watch_timer.stop()
        self._watch_btn.setChecked(False)
        self._watch_btn.setText("Watch (Off)")
        self._guide_overlay.clear_annotations()
        if self._live.is_running:
            self._live.stop()
            self._live_btn.setChecked(False)
            self._live_btn.setText("Live (Off)")
        self._approval_card.setVisible(False)
        self._consent_card.setVisible(False)
        self._pause_btn.setText("Pause")

    def _answer_consent(self, allowed: bool) -> None:
        self._consent_card.setVisible(False)
        self._controller.resolve_consent(allowed)

    def _answer_approval(self, decision: str) -> None:
        if decision == "approved" and self._high_risk_ack.isVisible() and not self._high_risk_ack.isChecked():
            return
        self._approval_timer.stop()
        self._pending_approval_expires_at = None
        self._high_risk_ack.setChecked(False)
        self._high_risk_ack.setVisible(False)
        self._approve_btn.setEnabled(True)
        self._approval_card.setVisible(False)
        self._canvas.set_click_marker(None, None)
        self._controller.resolve_approval(decision)

    def _handle_controller_event(self, event_type: str, payload) -> None:
        if event_type == "status":
            self._status_bar_lbl.setText(str(payload))
        elif event_type == "error":
            self._feed_list.addItem(f"ERROR: {payload}")
            self._status_bar_lbl.setText(f"Error: {payload}")
        elif event_type == "companion":
            state, msg = payload
            self._overlay.set_state(state, msg)
        elif event_type == "companion_move":
            sx, sy, lbl = payload
            self._overlay.fly_near(sx, sy, lbl)
        elif event_type == "guide_annotation":
            if isinstance(payload, tuple) and len(payload) == 2:
                ann, geom = payload
                self._canvas.set_guide_annotation(ann)
                self._guide_overlay.show_annotation(ann, geom)
            else:
                self._canvas.set_guide_annotation(payload)
        elif event_type == "frame_preview":
            self._canvas.set_image(payload.outgoing_image)
        elif event_type == "run_started":
            run: RunRecord = payload
            self._feed_list.addItem(f"--- Run {run.run_id} ({run.mode.value} · {run.provider}:{run.model_id}) ---")
        elif event_type == "step_recorded":
            step: StepRecord = payload
            ver = step.verification.verdict.value if step.verification else "-"
            self._feed_list.addItem(
                f"#{step.step_index} [{step.approval_decision}] {step.sanitized_action} (verify: {ver}, {step.clocks.total_ms:.0f}ms)"
            )
            self._feed_list.scrollToBottom()
        elif event_type == "consent_required":
            pc: PendingConsent = payload
            self._canvas.set_image(pc.frame.outgoing_image)
            self._consent_text.setText(
                f"<b>Destination:</b> {pc.destination}<br>"
                f"<b>Task:</b> {pc.task}<br>"
                f"<b>Outgoing frame:</b> {pc.frame.outgoing_image.width}×{pc.frame.outgoing_image.height}px "
                f"(hash {pc.frame.frame_hash[:10]}). Check the preview on the left before sending."
            )
            self._consent_card.setVisible(True)
        elif event_type == "approval_required":
            pa: PendingApproval = payload
            self._canvas.set_image(pa.frame.outgoing_image)
            self._canvas.set_click_marker(pa.proposal.x, pa.proposal.y, pa.proposal.target)
            self._pending_approval_expires_at = pa.token.expires_at
            exp_s = max(0, int(pa.token.expires_at - time.time()))
            is_drive = self._mode == ExecutionMode.DRIVE
            if pa.requires_explicit_ack:
                self._approval_risk_badge.setText(f"HIGH RISK · {pa.policy_category.upper()}")
                self._approval_risk_badge.setProperty("badge", "error")
                self._high_risk_ack.setChecked(False)
                self._high_risk_ack.setVisible(True)
                self._approve_btn.setEnabled(False)
            else:
                self._approval_risk_badge.setText("MEDIUM RISK · DRIVE FOCUS" if is_drive else "LOW RISK · BACKGROUND")
                self._approval_risk_badge.setProperty("badge", "error" if is_drive else "warn")
                self._high_risk_ack.setChecked(False)
                self._high_risk_ack.setVisible(False)
                self._approve_btn.setEnabled(True)
            self._approval_risk_badge.style().polish(self._approval_risk_badge)
            self._approval_countdown_lbl.setText(f"{exp_s}s left")
            text_note = (
                f"<br><b>Exact text to type:</b> <code>{pa.proposal.text}</code>"
                if pa.proposal.text is not None
                else ""
            )
            self._approval_detail.setText(
                f"<b>App:</b> {pa.frame.geometry.process_name} &nbsp;|&nbsp; "
                f"<b>Action:</b> {pa.proposal.action.value} &nbsp;|&nbsp; "
                f"<b>Token:</b> <code>{pa.token.token_id[:8]}</code><br>"
                f"<b>Target:</b> {pa.proposal.target}{text_note}<br>"
                f"<b>Expected change:</b> {pa.proposal.expected_change}<br>"
                f"<b>Reason:</b> {pa.proposal.reason}"
            )
            self._approval_card.setVisible(True)
            self._approval_timer.start()
        elif event_type == "run_finished":
            run = payload
            self._approval_timer.stop()
            self._pending_approval_expires_at = None
            self._feed_list.addItem(f"Finished: {run.stop_reason}")
            self._feed_list.scrollToBottom()
            self._approval_card.setVisible(False)
            self._consent_card.setVisible(False)
            self._artifacts_tab.refresh()

    def _toggle_voice_ptt(self) -> None:
        if self._ptt_busy.is_set():
            return
        self._ptt_busy.set()
        if self._ptt.is_recording:
            self._ptt_btn.setText("Stopping...")

            def _stop_work() -> None:
                try:
                    wav, _peak = self._ptt.stop()
                    self._ptt_state_sig.emit(False, "Transcribing...")
                    if not wav:
                        self._transcript_sig.emit("error", "No audio captured.")
                        return
                    silent, rms = is_silent_wav(wav)
                    if silent:
                        self._transcript_sig.emit(
                            "error",
                            f"Silent recording (RMS={rms:.4f}). If using Bluetooth earbuds, pick your wired/laptop mic in Settings.",
                        )
                        return
                    self._transcribe_worker(wav)
                finally:
                    self._ptt_busy.clear()

            threading.Thread(target=_stop_work, name="skydive-ptt-stop", daemon=True).start()
        else:
            dev_idx = self._settings.mic_device_index
            self._ptt_btn.setText("Opening Mic...")

            def _start_work() -> None:
                try:
                    ok, msg = self._ptt.start(device_index=dev_idx)
                    self._ptt_state_sig.emit(ok, msg)
                finally:
                    self._ptt_busy.clear()

            threading.Thread(target=_start_work, name="skydive-ptt-start", daemon=True).start()

    def _check_ptt_auto_stop(self) -> None:
        if not self._ptt.is_recording:
            self._ptt_auto_timer.stop()
            return
        if self._ptt.should_auto_stop(silence_seconds=1.4, max_seconds=10.0):
            self._ptt_auto_timer.stop()
            self._toggle_voice_ptt()

    def _on_ptt_state(self, is_recording: bool, status_msg: str) -> None:
        if is_recording:
            self._ptt_btn.setText("Stop")
            self._overlay.set_state(CompanionState.LISTENING, "Listening...")
            self._status_bar_lbl.setText(f"{status_msg} (stops automatically after you finish)")
            self._ptt_auto_timer.start()
        else:
            self._ptt_auto_timer.stop()
            self._ptt_btn.setText("Talk")
            if status_msg == "Transcribing...":
                self._overlay.set_state(CompanionState.THINKING, "Transcribing...")
            else:
                self._overlay.set_state(CompanionState.ERROR, "Mic unavailable")
                self._status_bar_lbl.setText(f"Microphone: {status_msg}")
                logging.getLogger("skydive_pro").warning("Mic error: %s", status_msg)
                self._feed_list.addItem(f"Mic error: {status_msg}")

    def _transcribe_worker(self, wav_bytes: bytes) -> None:
        try:
            has_gemini = bool(self._credentials.get_key("gemini"))
            backend = choose_stt_backend(
                self._settings.stt_backend,
                has_gemini_key=has_gemini,
                whisper_url=self._settings.whisper_local_url,
            )
            if backend == "whisper-local":
                txt = transcribe_whisper_local(
                    self._settings.whisper_local_url, wav_bytes, language=self._settings.stt_language
                )
            elif backend == "windows-offline":
                txt = transcribe_windows_offline(wav_bytes, language=self._settings.stt_language)
            else:
                prov = build_provider(self._settings, self._credentials, override_provider="gemini")
                txt = prov.transcribe_audio(
                    model=self._settings.model if self._settings.provider == "gemini" else DEFAULT_GEMINI_MODEL,
                    wav_bytes=wav_bytes,
                    language=self._settings.stt_language,
                )
            self._transcript_sig.emit("ok", txt)
        except Exception as exc:
            self._transcript_sig.emit("error", str(exc))

    def _handle_voice_result(self, kind: str, msg: str) -> None:
        if kind == "ok" and msg:
            self._task_input.setText(msg)
            if self._settings.auto_run_voice:
                self._status_bar_lbl.setText(f"Voice heard: \"{msg}\" — running automatically...")
                self._overlay.set_state(CompanionState.WORKING, "Running voice task...")
                self._start_run()
            else:
                self._status_bar_lbl.setText("Transcribed voice command — review and press Go.")
                self._overlay.set_state(CompanionState.IDLE, "Voice ready")
        elif kind == "ok":
            self._status_bar_lbl.setText(
                "No words detected — try speaking closer to the mic (or add a free Gemini key in Settings for better accuracy)."
            )
            self._overlay.set_state(CompanionState.IDLE, "Try again")
        else:
            logging.getLogger("skydive_pro").warning("Voice error: %s", msg)
            self._status_bar_lbl.setText(f"Voice error: {msg}")
            self._feed_list.addItem(f"Voice error: {msg}")
            self._feed_list.scrollToBottom()
            low = (msg or "").lower()
            if "no audio" in low:
                pill_txt = "No audio"
            elif "silent" in low:
                pill_txt = "Mic too quiet"
            else:
                pill_txt = "Speech error"
            self._overlay.set_state(CompanionState.ERROR, pill_txt)

    def _toggle_live(self) -> None:
        if self._live.is_running:
            self._live.stop()
            self._live_btn.setChecked(False)
            self._live_btn.setText("Live (Off)")
            return
        ok, msg = self._live.can_enable()
        if not ok:
            self._live_btn.setChecked(False)
            QMessageBox.information(self, "Live Mode", msg)
            return
        ans = QMessageBox.question(
            self,
            "Enable Live Mode?",
            "Live mode streams microphone audio to Gemini Live while active. Free-tier keys may hit rate limits. Continue?",
        )
        if ans != QMessageBox.StandardButton.Yes:
            self._live_btn.setChecked(False)
            return
        started, smsg = self._live.start(
            on_status=lambda s: self._event_sig.emit("status", s),
            on_transcript=lambda t: self._transcript_sig.emit("ok", t),
            on_error=lambda e: self._event_sig.emit("error", e),
        )
        if started:
            self._live_btn.setText("Live (On)")
        else:
            self._live_btn.setChecked(False)
            QMessageBox.warning(self, "Live Mode", smsg)

    def closeEvent(self, event) -> None:
        self._ptt_auto_timer.stop()
        self._approval_timer.stop()
        self._watch_timer.stop()
        self._hotkeys.stop()
        self._controller.emergency_stop("Window closed")
        self._controller.disable_emergency_stop()
        if self._live.is_running:
            self._live.stop()
        if self._ptt.is_recording:
            self._ptt.stop()
        self._guide_overlay.close()
        self._palette.close()
        self._overlay.close()
        if self._tray is not None:
            self._tray.hide()
        if self._practice_win:
            self._practice_win.close()
        super().closeEvent(event)
