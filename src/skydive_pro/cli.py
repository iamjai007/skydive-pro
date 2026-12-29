"""Command-line entry point for Skydive Pro (gui, practice, doctor, run, replay, mcp, notes)."""

from __future__ import annotations

import argparse
import os
import sys

from .app_notes import AppNotesStore
from .artifacts import ArtifactStore
from .config import get_app_data_dir, load_settings
from .controller import RunController
from .credentials import CredentialStore
from .mcp_server import run_mcp_http, run_mcp_stdio
from .models import ExecutionMode
from .platform import create_desktop_adapter


def _cmd_gui(args: argparse.Namespace) -> int:
    from PySide6.QtWidgets import QApplication

    from .logging_setup import setup_logging
    from .ui.main_window import MainWindow
    from .ui.theme import DARK_STYLESHEET

    setup_logging()
    settings = load_settings()
    credentials = CredentialStore()
    artifacts = ArtifactStore(retention_days=settings.retention_days)
    notes = AppNotesStore()
    adapter = create_desktop_adapter(use_fake=args.fake)

    app = QApplication(sys.argv)
    app.setApplicationName("Skydive Pro")
    app.setStyleSheet(DARK_STYLESHEET)

    win = MainWindow(
        adapter=adapter,
        settings=settings,
        credentials=credentials,
        artifacts=artifacts,
        notes=notes,
    )
    win.show()
    if args.open_practice:
        win._open_practice_window()  # noqa: SLF001
    return app.exec()


def _cmd_practice(_args: argparse.Namespace) -> int:
    from PySide6.QtWidgets import QApplication

    from .ui.practice_window import PracticeWindow
    from .ui.theme import DARK_STYLESHEET

    app = QApplication(sys.argv)
    app.setStyleSheet(DARK_STYLESHEET)
    pw = PracticeWindow()
    pw.show()
    return app.exec()


def _cmd_doctor(_args: argparse.Namespace) -> int:
    settings = load_settings()
    creds = CredentialStore()
    artifacts = ArtifactStore(retention_days=settings.retention_days)
    adapter = create_desktop_adapter(use_fake=False)
    print(f"Skydive Pro Doctor")
    print(f"  Platform adapter : {adapter.platform_name}")
    print(f"  Python           : {sys.version.split()[0]}")
    print(f"  Active provider  : {settings.provider} ({settings.model})")
    print(f"  Key source       : {creds.key_source(settings.provider)}")
    ks = creds.inspect_backend()
    print(f"  Keyring vault    : {'OK' if ks.available else 'LIMITED'} — {ks.detail}")
    print(f"  Artifact dir     : {artifacts.base_dir}")
    print(f"  Saved runs       : {len(artifacts.list_runs())}")
    print("  Subsystems:")
    for st in adapter.check_permissions():
        print(f"    - [{st.status.upper():8}] {st.title}: {st.detail}")
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    settings = load_settings()
    creds = CredentialStore()
    artifacts = ArtifactStore(retention_days=settings.retention_days)
    adapter = create_desktop_adapter(use_fake=args.fake)
    if args.provider:
        settings.provider = args.provider
    ctrl = RunController(adapter=adapter, settings=settings, credentials=creds, artifacts=artifacts)
    wins = adapter.list_windows()
    if not wins:
        print("No eligible windows found.")
        return 1
    mode = ExecutionMode(args.mode)
    ok, msg = ctrl.start_run(
        hwnd=wins[0].hwnd,
        task=args.text,
        mode=mode,
        auto_approve_for_tests=(args.fake and mode != ExecutionMode.DRY_RUN),
        skip_consent_for_local_or_tests=(settings.provider in ("demo", "ollama") or args.fake),
    )
    if not ok:
        print(f"Failed: {msg}")
        return 1
    run = ctrl.wait_until_done(timeout=30.0)
    if run:
        print(f"Run {run.run_id} finished: {run.stop_reason}")
        for s in run.steps:
            print(f"  #{s.step_index} [{s.approval_decision}] {s.sanitized_action} ({s.clocks.total_ms:.0f}ms)")
    return 0


def _cmd_replay(_args: argparse.Namespace) -> int:
    artifacts = ArtifactStore()
    runs = artifacts.list_runs()
    if not runs:
        print("No saved runs found.")
        return 0
    r = runs[0]
    print(artifacts.render_export_markdown(r))
    return 0


def _cmd_mcp(args: argparse.Namespace) -> int:
    if args.http:
        host, port_str = args.http.rsplit(":", 1)
        token = os.environ.get("SKYDIVE_MCP_TOKEN", "")
        return run_mcp_http(host=host, port=int(port_str), token=token, use_fake=args.fake)
    return run_mcp_stdio(use_fake=args.fake)


def _cmd_notes(args: argparse.Namespace) -> int:
    store = AppNotesStore()
    if args.notes_cmd == "add":
        ok, msg = store.add_note(args.app, args.note)
        print(msg)
        return 0 if ok else 1
    if args.notes_cmd == "clear":
        store.clear()
        print("Cleared all per-app notes.")
        return 0
    all_notes = store.list_all()
    if not all_notes:
        print("No per-app notes stored.")
    for app_name, items in all_notes.items():
        print(f"[{app_name}]")
        for n in items:
            print(f"  - {n}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="skydive-pro", description="Skydive Pro — voice & vision desktop assistant")
    parser.add_argument("--fake", action="store_true", help="Use offline simulated fixture window (when launching GUI)")
    parser.add_argument("--open-practice", action="store_true", help="Open built-in Practice window automatically (when launching GUI)")
    sub = parser.add_subparsers(dest="cmd")

    p_gui = sub.add_parser("gui", help="Launch main desktop UI (default)")
    p_gui.add_argument("--fake", action="store_true", help="Use offline simulated fixture window")
    p_gui.add_argument("--open-practice", action="store_true", help="Open built-in Practice window automatically")

    sub.add_parser("practice", help="Open standalone Practice window")
    sub.add_parser("doctor", help="Inspect host adapter, vault, keys, and readiness")

    p_run = sub.add_parser("run", help="Run a task from CLI (dry-run by default)")
    p_run.add_argument("--text", required=True, help="Task instruction")
    p_run.add_argument("--mode", choices=["dry-run", "guide", "background"], default="dry-run")
    p_run.add_argument("--provider", default=None, help="Explicit provider override (e.g. demo, gemini)")
    p_run.add_argument("--fake", action="store_true", help="Run against offline simulated fixture")

    sub.add_parser("replay", help="Print 6-clock Markdown report of latest run")
    p_bench = sub.add_parser("bench", help="Run offline latency & safety gate benchmarks")
    p_bench.add_argument("--iterations", type=int, default=50)

    p_mcp = sub.add_parser("mcp", help="Run local MCP server (stdio by default)")
    p_mcp.add_argument("--http", default=None, help="Optional loopback host:port (requires SKYDIVE_MCP_TOKEN)")
    p_mcp.add_argument("--fake", action="store_true", help="Use offline fixture adapter")

    p_notes = sub.add_parser("notes", help="Manage per-app notes")
    nsub = p_notes.add_subparsers(dest="notes_cmd")
    p_nadd = nsub.add_parser("add", help="Add a note for one app")
    p_nadd.add_argument("app")
    p_nadd.add_argument("note")
    nsub.add_parser("clear", help="Clear all app notes")

    args = parser.parse_args(argv)
    if args.cmd in (None, "gui"):
        if not hasattr(args, "fake"):
            args.fake = False
            args.open_practice = False
        return _cmd_gui(args)
    if args.cmd == "practice":
        return _cmd_practice(args)
    if args.cmd == "doctor":
        return _cmd_doctor(args)
    if args.cmd == "run":
        return _cmd_run(args)
    if args.cmd == "replay":
        return _cmd_replay(args)
    if args.cmd == "bench":
        from .bench import format_benchmark_markdown, run_offline_benchmarks

        print(format_benchmark_markdown(run_offline_benchmarks(iterations=args.iterations)))
        return 0
    if args.cmd == "mcp":
        return _cmd_mcp(args)
    if args.cmd == "notes":
        return _cmd_notes(args)
    return 0
