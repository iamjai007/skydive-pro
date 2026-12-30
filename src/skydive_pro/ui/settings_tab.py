"""Settings Tab: Model/BYOM picker, Keychain key field, Voice/Mic diagnostics, App Notes & Safety."""

from __future__ import annotations

import threading
import webbrowser

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..app_notes import AppNotesStore
from ..config import DEFAULT_GEMINI_MODEL, PROVIDER_CATALOG, AppSettings, save_settings
from ..credentials import CredentialStore
from ..providers import build_provider
from ..voice import PushToTalkRecorder, get_cached_input_devices, list_input_devices


class SettingsTab(QWidget):
    """Configures providers (Gemini default, BYOM opt-in, Demo), keys, voice, safety & notes."""

    _mic_level_sig = Signal(float)
    _mics_loaded_sig = Signal(object)
    _bg_msg_sig = Signal(str, str, bool)  # (title, message, is_warning)
    _models_loaded_sig = Signal(str, object)

    def __init__(
        self,
        *,
        settings: AppSettings,
        credentials: CredentialStore,
        notes: AppNotesStore,
        on_settings_changed=None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._credentials = credentials
        self._notes = notes
        self._on_changed = on_settings_changed
        self._mic_tester = PushToTalkRecorder()
        self._auto_pick_ollama_model = False
        self._mic_level_sig.connect(lambda rms: self._mic_meter.setValue(min(100, int(rms * 300))))
        self._mics_loaded_sig.connect(self._populate_mics)
        self._bg_msg_sig.connect(
            lambda title, msg, warn: (QMessageBox.warning if warn else QMessageBox.information)(self, title, msg)
        )
        self._models_loaded_sig.connect(self._apply_models_list)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        root = QVBoxLayout(content)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(14)

        # --- Card 0: One-Click Free AI Setup (Zero Extra Cost!) ---
        c0 = QFrame()
        c0.setProperty("card", True)
        l0 = QVBoxLayout(c0)
        l0.setSpacing(8)
        h0 = QLabel("QUICK FREE AI SETUP (ZERO COST — NO CREDIT CARD OPTIONS)")
        h0.setProperty("role", "section")
        l0.addWidget(h0)
        d0 = QLabel(
            "Choose any free option below. Keys are stored only in Windows Credential Manager (never in chat or files)."
        )
        d0.setProperty("role", "muted")
        d0.setWordWrap(True)
        l0.addWidget(d0)
        fbr = QHBoxLayout()
        b_gem_free = QPushButton("Gemini Free Key ($0)")
        b_gem_free.setProperty("role", "primary")
        b_gem_free.clicked.connect(lambda: self._quick_setup_provider("gemini", DEFAULT_GEMINI_MODEL, "https://aistudio.google.com/apikey"))
        fbr.addWidget(b_gem_free)
        b_gem_pro = QPushButton("Claim AI Pro Credits")
        b_gem_pro.clicked.connect(lambda: self._quick_setup_provider("gemini", DEFAULT_GEMINI_MODEL, "https://aistudio.google.com"))
        fbr.addWidget(b_gem_pro)
        b_or_free = QPushButton("OpenRouter Free (No Card)")
        b_or_free.clicked.connect(lambda: self._quick_setup_provider("openrouter", "openrouter/free", "https://openrouter.ai/keys"))
        fbr.addWidget(b_or_free)
        b_ollama = QPushButton("Use Local Ollama (Unlimited)")
        b_ollama.clicked.connect(lambda: self._quick_setup_provider("ollama", "qwen2.5vl:3b", ""))
        fbr.addWidget(b_ollama)
        l0.addLayout(fbr)
        root.addWidget(c0)

        # --- Card 1: AI Model & Masked API Key ---
        c1 = QFrame()
        c1.setProperty("card", True)
        l1 = QVBoxLayout(c1)
        l1.setSpacing(10)
        h1 = QLabel("AI MODEL & PRIVATE KEY STORAGE")
        h1.setProperty("role", "section")
        l1.addWidget(h1)
        sub1 = QLabel(
            "Starts free out of the box (no key required). Paste any API key below and click Save Key to automatically "
            "switch to it — or pick any desired provider & model manually below."
        )
        sub1.setProperty("role", "muted")
        sub1.setWordWrap(True)
        l1.addWidget(sub1)

        row_p = QHBoxLayout()
        row_p.addWidget(QLabel("Provider:"))
        self._provider_combo = QComboBox()
        for pid, meta in PROVIDER_CATALOG.items():
            self._provider_combo.addItem(meta["label"], pid)
        idx = self._provider_combo.findData(self._settings.provider)
        if idx >= 0:
            self._provider_combo.setCurrentIndex(idx)
        self._provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        row_p.addWidget(self._provider_combo, 1)

        row_p.addWidget(QLabel("Model:"))
        self._model_combo = QComboBox()
        self._model_combo.setEditable(True)
        row_p.addWidget(self._model_combo, 1)

        list_btn = QPushButton("List Models")
        list_btn.clicked.connect(self._refresh_models)
        row_p.addWidget(list_btn)
        l1.addLayout(row_p)

        row_k = QHBoxLayout()
        row_k.addWidget(QLabel("API Key:"))
        self._key_input = QLineEdit()
        self._key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self._key_input.setPlaceholderText("Paste API key here (masked, never shown in logs or artifacts)")
        row_k.addWidget(self._key_input, 1)

        self._mem_only = QCheckBox("Memory only")
        row_k.addWidget(self._mem_only)

        save_key_btn = QPushButton("Save Key")
        save_key_btn.setProperty("role", "primary")
        save_key_btn.clicked.connect(self._save_key)
        row_k.addWidget(save_key_btn)

        del_key_btn = QPushButton("Delete Key")
        del_key_btn.clicked.connect(self._delete_key)
        row_k.addWidget(del_key_btn)
        l1.addLayout(row_k)

        self._key_status = QLabel("")
        self._key_status.setProperty("role", "muted")
        l1.addWidget(self._key_status)

        self._strict_gemini = QCheckBox("Strict Gemini-only mode (refuse non-Gemini cloud providers; zero silent switching always enforced)")
        self._strict_gemini.setChecked(self._settings.strict_gemini_only)
        l1.addWidget(self._strict_gemini)

        row_ollama = QHBoxLayout()
        row_ollama.addWidget(QLabel("Local Ollama URL (loopback only):"))
        self._ollama_url = QLineEdit(self._settings.ollama_base_url)
        row_ollama.addWidget(self._ollama_url, 1)
        probe_btn = QPushButton("Test Synthetic Image + JSON")
        probe_btn.clicked.connect(self._probe_model)
        row_ollama.addWidget(probe_btn)
        l1.addLayout(row_ollama)

        row_fast = QHBoxLayout()
        row_fast.addWidget(QLabel("Fast Verifier Model (optional):"))
        self._verifier_input = QLineEdit(self._settings.verifier_model)
        self._verifier_input.setPlaceholderText(f"e.g. {DEFAULT_GEMINI_MODEL} (leave blank to use main model)")
        row_fast.addWidget(self._verifier_input, 1)
        l1.addLayout(row_fast)
        root.addWidget(c1)

        # --- Card 2: Voice & Microphone Diagnostics ---
        c2 = QFrame()
        c2.setProperty("card", True)
        l2 = QVBoxLayout(c2)
        l2.setSpacing(10)
        h2 = QLabel("VOICE, MICROPHONE & SPOKEN REPLIES")
        h2.setProperty("role", "section")
        l2.addWidget(h2)

        vr = QHBoxLayout()
        vr.addWidget(QLabel("Speech-to-Text:"))
        self._stt_combo = QComboBox()
        self._stt_combo.addItem("Auto (Gemini -> Local Whisper -> Windows Offline)", "auto")
        self._stt_combo.addItem("Cloud (Gemini — enables Live mode)", "cloud")
        self._stt_combo.addItem("Local Whisper server (127.0.0.1 loopback only)", "whisper-local")
        self._stt_combo.addItem("Windows Offline Speech (no key, basic accuracy)", "windows-offline")
        sidx = self._stt_combo.findData(self._settings.stt_backend)
        if sidx >= 0:
            self._stt_combo.setCurrentIndex(sidx)
        vr.addWidget(self._stt_combo, 1)

        vr.addWidget(QLabel("Whisper URL:"))
        self._whisper_url = QLineEdit(self._settings.whisper_local_url)
        vr.addWidget(self._whisper_url, 1)
        l2.addLayout(vr)

        mr = QHBoxLayout()
        mr.addWidget(QLabel("Microphone:"))
        self._mic_combo = QComboBox()
        self._mic_combo.addItem("System Default (Auto)", None)
        cached_mics = get_cached_input_devices()
        if cached_mics is not None:
            for dev in cached_mics:
                self._mic_combo.addItem(f"{dev.name} ({dev.channels}ch)", dev.index)
        mr.addWidget(self._mic_combo, 1)
        self._mic_test_btn = QPushButton("Test Mic Level")
        self._mic_test_btn.clicked.connect(self._toggle_mic_test)
        mr.addWidget(self._mic_test_btn)
        l2.addLayout(mr)

        self._mic_meter = QProgressBar()
        self._mic_meter.setRange(0, 100)
        self._mic_meter.setValue(0)
        self._mic_meter.setFormat("Mic Level: %p% (checks for silent Bluetooth earbuds)")
        l2.addWidget(self._mic_meter)

        self._speak_chk = QCheckBox("Speak replies aloud using offline Windows SAPI (no API key)")
        self._speak_chk.setChecked(self._settings.speak_replies)
        l2.addWidget(self._speak_chk)

        self._auto_voice_chk = QCheckBox("Auto-run voice commands right after speaking (skip clicking Go)")
        self._auto_voice_chk.setChecked(self._settings.auto_run_voice)
        l2.addWidget(self._auto_voice_chk)

        hk_row = QHBoxLayout()
        hk_row.addWidget(QLabel("Push-to-Talk Hotkey:"))
        self._ptt_hk = QLineEdit(self._settings.ptt_hotkey)
        self._ptt_hk.setFixedWidth(150)
        hk_row.addWidget(self._ptt_hk)
        hk_row.addWidget(QLabel("Quick Ask Palette:"))
        self._pal_hk = QLineEdit(self._settings.palette_hotkey)
        self._pal_hk.setFixedWidth(150)
        hk_row.addWidget(self._pal_hk)
        self._global_hk_chk = QCheckBox("Enable global hotkeys")
        self._global_hk_chk.setChecked(self._settings.global_hotkeys_enabled)
        hk_row.addWidget(self._global_hk_chk)
        hk_row.addStretch()
        l2.addLayout(hk_row)
        root.addWidget(c2)

        # --- Card 3: Safety & Privacy Controls ---
        c3 = QFrame()
        c3.setProperty("card", True)
        l3 = QVBoxLayout(c3)
        l3.setSpacing(8)
        h3 = QLabel("SAFETY, PRIVACY & RETENTION")
        h3.setProperty("role", "section")
        l3.addWidget(h3)

        self._allow_drive = QCheckBox("Allow Drive mode (lets Skydive Pro move your real mouse & keyboard after approval)")
        self._allow_drive.setChecked(self._settings.allow_drive_mode)
        l3.addWidget(self._allow_drive)

        sp_row = QHBoxLayout()
        sp_row.addWidget(QLabel("Safety Profile:"))
        self._safety_combo = QComboBox()
        self._safety_combo.addItem("Strict (Default — hard-blocks deletion, sending, payment, credentials & shell)", "strict")
        self._safety_combo.addItem("Power User (Confirm All — allows sensitive actions with explicit high-risk checkbox)", "power_user")
        sp_idx = self._safety_combo.findData(self._settings.safety_profile)
        if sp_idx >= 0:
            self._safety_combo.setCurrentIndex(sp_idx)
        sp_row.addWidget(self._safety_combo, 1)
        l3.addLayout(sp_row)

        self._require_consent = QCheckBox("Show outgoing image, task, and destination consent preview before cloud requests")
        self._require_consent.setChecked(self._settings.require_outgoing_consent)
        l3.addWidget(self._require_consent)

        self._save_imgs = QCheckBox("Opt-in: save redacted before/after images to disk (unchecked = memory only)")
        self._save_imgs.setChecked(self._settings.save_images_opt_in)
        l3.addWidget(self._save_imgs)

        self._hide_pms = QCheckBox("Auto-blackout password manager & OS credential windows")
        self._hide_pms.setChecked(self._settings.hide_password_managers)
        l3.addWidget(self._hide_pms)

        self._instant_chk = QCheckBox("Enable <1ms instant commands (zero AI calls for scroll/zoom/open/quoted text)")
        self._instant_chk.setChecked(self._settings.enable_instant_commands)
        l3.addWidget(self._instant_chk)

        self._hands_free_chk = QCheckBox(
            "Hands-Free: auto-approve safe everyday steps (sensitive, sending, deleting, paying, passwords & shortcuts still ask)"
        )
        self._hands_free_chk.setChecked(self._settings.auto_approve_safe_steps)
        l3.addWidget(self._hands_free_chk)

        self._assistive_chk = QCheckBox("Assistive pointer tolerance (prevents drift from cancelling Drive mode)")
        self._assistive_chk.setChecked(self._settings.assistive_pointer_mode)
        l3.addWidget(self._assistive_chk)

        rr = QHBoxLayout()
        rr.addWidget(QLabel("Artifact retention (days):"))
        self._retention_spin = QSpinBox()
        self._retention_spin.setRange(1, 90)
        self._retention_spin.setValue(self._settings.retention_days)
        rr.addWidget(self._retention_spin)
        rr.addWidget(QLabel("Max steps/run:"))
        self._max_steps_spin = QSpinBox()
        self._max_steps_spin.setRange(1, 25)
        self._max_steps_spin.setValue(self._settings.max_steps)
        rr.addWidget(self._max_steps_spin)
        rr.addStretch()
        save_btn = QPushButton("Save Settings")
        save_btn.setProperty("role", "primary")
        save_btn.clicked.connect(self._save_all_settings)
        rr.addWidget(save_btn)
        l3.addLayout(rr)
        root.addWidget(c3)

        # --- Card 4: Per-App Notes (Freefall parity) ---
        c4 = QFrame()
        c4.setProperty("card", True)
        l4 = QVBoxLayout(c4)
        l4.setSpacing(8)
        h4 = QLabel("PER-APP NOTES (SENT ONLY FOR MATCHING APP; NEVER BYPASS CONFIRMATIONS)")
        h4.setProperty("role", "section")
        l4.addWidget(h4)

        self._notes_list = QListWidget()
        self._notes_list.setMaximumHeight(110)
        l4.addWidget(self._notes_list)

        nr = QHBoxLayout()
        self._note_app = QLineEdit()
        self._note_app.setPlaceholderText("App process (e.g. notepad)")
        self._note_app.setFixedWidth(180)
        nr.addWidget(self._note_app)
        self._note_text = QLineEdit()
        self._note_text.setPlaceholderText("Short instruction for that app only...")
        nr.addWidget(self._note_text, 1)
        add_n = QPushButton("Add Note")
        add_n.clicked.connect(self._add_note)
        nr.addWidget(add_n)
        clr_n = QPushButton("Clear All")
        clr_n.clicked.connect(self._clear_notes)
        nr.addWidget(clr_n)
        l4.addLayout(nr)
        root.addWidget(c4)
        root.addStretch()

        scroll.setWidget(content)
        outer.addWidget(scroll)

        self._on_provider_changed()
        self._refresh_notes_list()

    def _on_provider_changed(self) -> None:
        pid = self._provider_combo.currentData()
        meta = PROVIDER_CATALOG.get(pid, {})
        self._model_combo.clear()
        for m in meta.get("suggested_models", []):
            self._model_combo.addItem(m)
        if pid == self._settings.provider and self._settings.model:
            self._model_combo.setCurrentText(self._settings.model)
        src = self._credentials.key_source(pid)
        note = meta.get("free_tier_note", "")
        self._key_status.setText(
            f"Key status for '{pid}': {src} · {note}  |  Destination: {meta.get('disclosure', '')}"
        )

    def _quick_setup_provider(self, provider_id: str, default_model: str, url: str) -> None:
        idx = self._provider_combo.findData(provider_id)
        if idx >= 0:
            self._provider_combo.setCurrentIndex(idx)
        self._model_combo.setCurrentText(default_model)
        self._settings.provider = provider_id
        self._settings.model = default_model
        save_settings(self._settings)
        if self._on_changed:
            self._on_changed()
        if url:
            try:
                webbrowser.open(url)
            except Exception:
                pass
            self._key_status.setText(
                f"Switched to {provider_id}:{default_model}. Opened {url} — paste your key above, click Save Key, then Test."
            )
        else:
            # Local Ollama: auto-discover and pick best installed local vision model!
            self._auto_pick_ollama_model = True
            self._key_status.setText(
                "Switched to local Ollama. Checking http://127.0.0.1:11434 to pick your best installed vision model..."
            )
            self._refresh_models()

    def _save_key(self) -> None:
        pid = self._provider_combo.currentData()
        raw = self._key_input.text().strip()
        if not raw:
            QMessageBox.information(self, "API Key", "Enter an API key first.")
            return
        ok, msg = self._credentials.set_key(pid, raw, memory_only=self._mem_only.isChecked())
        self._key_input.clear()
        switched_note = ""
        if ok and self._settings.auto_select_saved_provider:
            chosen_model = self._model_combo.currentText().strip() or PROVIDER_CATALOG.get(pid, {}).get("default_model", "")
            self._settings.provider = pid
            self._settings.model = chosen_model
            save_settings(self._settings)
            switched_note = f"\nActive model automatically switched to {pid} · {chosen_model}."
        self._on_provider_changed()
        if self._on_changed:
            self._on_changed()
        QMessageBox.information(self, "Key Saved", (msg + switched_note) if ok else f"Failed: {msg}")

    def _delete_key(self) -> None:
        pid = self._provider_combo.currentData()
        self._credentials.delete_key(pid)
        # If the deleted key belonged to the active cloud provider, fall back cleanly to free Demo
        if pid == self._settings.provider and pid not in ("demo", "ollama"):
            self._settings.provider = "demo"
            self._settings.model = "demo-scripted-v1"
            save_settings(self._settings)
            didx = self._provider_combo.findData("demo")
            if didx >= 0:
                self._provider_combo.setCurrentIndex(didx)
        self._on_provider_changed()
        if self._on_changed:
            self._on_changed()

    def populate_mics_async(self, devs: list) -> None:
        self._mics_loaded_sig.emit(devs)

    def _populate_mics(self, devs: list) -> None:
        cur = self._mic_combo.currentData()
        if self._mic_combo.count() == 1 and cur is None:
            cur = self._settings.mic_device_index
        self._mic_combo.clear()
        self._mic_combo.addItem("System Default (Auto)", None)
        for dev in devs:
            self._mic_combo.addItem(f"{dev.name} ({dev.channels}ch)", dev.index)
        if cur is not None:
            idx = self._mic_combo.findData(cur)
            if idx >= 0:
                self._mic_combo.setCurrentIndex(idx)

    def _refresh_models(self) -> None:
        pid = self._provider_combo.currentData()

        def _work() -> None:
            try:
                prov = build_provider(self._settings, self._credentials, override_provider=pid)
                models = prov.list_models()
                self._models_loaded_sig.emit(pid, models)
            except Exception as exc:
                self._bg_msg_sig.emit("List Models", str(exc), True)

        threading.Thread(target=_work, name="skydive-list-models", daemon=True).start()

    def _apply_models_list(self, pid: str, models: list[str]) -> None:
        cur = self._model_combo.currentText()
        self._model_combo.clear()
        for m in models:
            self._model_combo.addItem(m)
        if self._auto_pick_ollama_model and pid == "ollama" and models:
            self._auto_pick_ollama_model = False
            picked = models[0]
            self._model_combo.setCurrentText(picked)
            self._settings.provider = "ollama"
            self._settings.model = picked
            save_settings(self._settings)
            if self._on_changed:
                self._on_changed()
            self._key_status.setText(f"Auto-selected local Ollama model: {picked}")
            QMessageBox.information(self, "Local Ollama Ready", f"Auto-selected best available model:\n{picked}")
            return
        if cur in models:
            self._model_combo.setCurrentText(cur)
        QMessageBox.information(self, "Models Listed", f"Loaded {len(models)} model option(s) for '{pid}'.")

    def _probe_model(self) -> None:
        pid = self._provider_combo.currentData()
        model = self._model_combo.currentText().strip()

        def _work() -> None:
            try:
                prov = build_provider(self._settings, self._credentials, override_provider=pid)
                ok, msg = prov.probe_synthetic(model)
                self._bg_msg_sig.emit("Synthetic Probe", msg, not ok)
            except Exception as exc:
                self._bg_msg_sig.emit("Synthetic Probe", str(exc), True)

        threading.Thread(target=_work, name="skydive-probe-model", daemon=True).start()

    def _toggle_mic_test(self) -> None:
        if self._mic_tester.is_recording:
            _wav, peak = self._mic_tester.stop()
            self._mic_test_btn.setText("Test Mic Level")
            hint = "Good signal!" if peak >= 0.02 else "Very low/silent! Check Bluetooth earbuds or Windows mic selection."
            self._mic_meter.setFormat(f"Peak: {int(peak * 100)}% — {hint}")
        else:
            dev_idx = self._mic_combo.currentData()
            ok, msg = self._mic_tester.start(
                device_index=dev_idx,
                on_level=lambda rms: self._mic_level_sig.emit(rms),
            )
            if ok:
                self._mic_test_btn.setText("Stop Test")
            else:
                QMessageBox.warning(self, "Mic Test", msg)

    def _save_all_settings(self) -> None:
        self._settings.provider = self._provider_combo.currentData()
        self._settings.model = self._model_combo.currentText().strip() or PROVIDER_CATALOG[self._settings.provider]["default_model"]
        self._settings.ollama_base_url = self._ollama_url.text().strip() or "http://127.0.0.1:11434/v1"
        self._settings.verifier_model = self._verifier_input.text().strip()
        self._settings.strict_gemini_only = self._strict_gemini.isChecked()
        self._settings.stt_backend = self._stt_combo.currentData()
        self._settings.whisper_local_url = self._whisper_url.text().strip() or "http://127.0.0.1:8178/v1"
        self._settings.mic_device_index = self._mic_combo.currentData()
        self._settings.speak_replies = self._speak_chk.isChecked()
        self._settings.auto_run_voice = self._auto_voice_chk.isChecked()
        self._settings.ptt_hotkey = self._ptt_hk.text().strip() or "Ctrl+Shift+Space"
        self._settings.palette_hotkey = self._pal_hk.text().strip() or "Ctrl+Alt+K"
        self._settings.global_hotkeys_enabled = self._global_hk_chk.isChecked()
        self._settings.allow_drive_mode = self._allow_drive.isChecked()
        self._settings.safety_profile = self._safety_combo.currentData() or "strict"
        self._settings.require_outgoing_consent = self._require_consent.isChecked()
        self._settings.save_images_opt_in = self._save_imgs.isChecked()
        self._settings.hide_password_managers = self._hide_pms.isChecked()
        self._settings.enable_instant_commands = self._instant_chk.isChecked()
        self._settings.auto_approve_safe_steps = self._hands_free_chk.isChecked()
        self._settings.assistive_pointer_mode = self._assistive_chk.isChecked()
        self._settings.retention_days = self._retention_spin.value()
        self._settings.max_steps = self._max_steps_spin.value()
        path = save_settings(self._settings)
        if self._on_changed:
            self._on_changed()
        QMessageBox.information(self, "Settings Saved", f"Non-secret settings saved to:\n{path}")

    def _refresh_notes_list(self) -> None:
        self._notes_list.clear()
        for app_name, note_list in self._notes.list_all().items():
            for n in note_list:
                self._notes_list.addItem(f"[{app_name}] {n}")

    def _add_note(self) -> None:
        ok, msg = self._notes.add_note(self._note_app.text(), self._note_text.text())
        if ok:
            self._note_text.clear()
            self._refresh_notes_list()
        else:
            QMessageBox.warning(self, "App Notes", msg)

    def _clear_notes(self) -> None:
        self._notes.clear()
        self._refresh_notes_list()
