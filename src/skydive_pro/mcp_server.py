"""Local MCP JSON-RPC 2.0 server (stdio + optional bearer-authenticated loopback HTTP).

Exposes Freefall-inspired tools routed through the EXACT same SafetyPolicy & controller:
- skydive_observe
- skydive_run_task
- skydive_task_status
- skydive_act (instant grammar / policy gated)
- skydive_stop
- skydive_set_mode
"""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

from .artifacts import ArtifactStore
from .config import load_settings
from .controller import RunController
from .credentials import CredentialStore
from .models import ExecutionMode
from .platform import create_desktop_adapter
from .policy import SafetyPolicy

TOOLS_SPEC: list[dict[str, Any]] = [
    {
        "name": "skydive_observe",
        "description": "List eligible windows and return current mode and latest run status (no raw desktop dump).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "skydive_run_task",
        "description": "Start a dry-run (default) task against a specified window handle or offline fixture.",
        "inputSchema": {
            "type": "object",
            "required": ["text"],
            "properties": {
                "text": {"type": "string"},
                "mode": {"type": "string", "enum": ["dry-run", "guide"]},
                "hwnd": {"type": "integer"},
            },
        },
    },
    {
        "name": "skydive_task_status",
        "description": "Return status of the active or most recent run.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "skydive_act",
        "description": "Validate a safe instant hotkey or command against the local safety policy gate.",
        "inputSchema": {
            "type": "object",
            "required": ["command"],
            "properties": {"command": {"type": "string"}},
        },
    },
    {
        "name": "skydive_stop",
        "description": "Trigger emergency stop immediately and release held inputs.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "skydive_set_mode",
        "description": "Switch safe preview mode (dry-run or guide) when idle.",
        "inputSchema": {
            "type": "object",
            "required": ["mode"],
            "properties": {"mode": {"type": "string", "enum": ["dry-run", "guide"]}},
        },
    },
]


class SkydiveMCPHandler:
    """Zero-extra-dependency MCP JSON-RPC 2.0 dispatcher."""

    def __init__(self, use_fake: bool = False) -> None:
        self.settings = load_settings()
        self.credentials = CredentialStore()
        self.artifacts = ArtifactStore(retention_days=self.settings.retention_days)
        self.adapter = create_desktop_adapter(use_fake=use_fake)
        self.controller = RunController(
            adapter=self.adapter,
            settings=self.settings,
            credentials=self.credentials,
            artifacts=self.artifacts,
        )
        self.policy = SafetyPolicy()
        self.mode = ExecutionMode.DRY_RUN

    def handle_request(self, req: dict[str, Any]) -> dict[str, Any] | None:
        rid = req.get("id")
        method = req.get("method", "")
        params = req.get("params") or {}

        if method == "notifications/initialized":
            return None

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": rid,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "serverInfo": {"name": "skydive-pro-mcp", "version": "1.0.0"},
                    "capabilities": {"tools": {}},
                },
            }

        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": rid, "result": {"tools": TOOLS_SPEC}}

        if method == "tools/call":
            name = params.get("name", "")
            args = params.get("arguments") or {}
            text_out = self._call_tool(name, args)
            return {
                "jsonrpc": "2.0",
                "id": rid,
                "result": {"content": [{"type": "text", "text": json.dumps(text_out, indent=2)}]},
            }

        return {
            "jsonrpc": "2.0",
            "id": rid,
            "error": {"code": -32601, "message": f"Unknown method '{method}'"},
        }

    def _call_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "skydive_observe":
            wins = self.adapter.list_windows()
            return {
                "mode": self.mode.value,
                "running": self.controller.is_running,
                "windows": [
                    {"hwnd": w.hwnd, "process": w.process_name, "size": f"{w.client_width}x{w.client_height}"}
                    for w in wins[:15]
                ],
            }
        if name == "skydive_set_mode":
            if self.controller.is_running:
                return {"ok": False, "error": "Cannot switch mode while a run is active"}
            raw_m = str(args.get("mode", "dry-run"))
            if raw_m not in ("dry-run", "guide"):
                return {"ok": False, "error": "MCP is restricted to dry-run and guide modes for safety"}
            self.mode = ExecutionMode(raw_m)
            return {"ok": True, "mode": self.mode.value}
        if name == "skydive_stop":
            self.controller.emergency_stop("Stopped via MCP")
            return {"ok": True, "status": "emergency_stop_triggered"}
        if name == "skydive_task_status":
            run = self.controller.active_run
            if not run:
                runs = self.artifacts.list_runs()
                run = runs[0] if runs else None
            if not run:
                return {"has_run": False}
            return {
                "has_run": True,
                "run_id": run.run_id,
                "mode": run.mode.value,
                "stop_reason": run.stop_reason,
                "steps": len(run.steps),
            }
        if name == "skydive_act":
            cmd = str(args.get("command", "")).strip()
            icmd = self.controller.instant.match(cmd)
            if not icmd:
                return {"ok": False, "error": "Command not in safe instant grammar"}
            if icmd.kind == "hotkey" and icmd.chord:
                chk = self.policy.evaluate_hotkey(icmd.chord)
                if chk.decision.value == "block":
                    return {"ok": False, "blocked": True, "reason": chk.reason}
            return {"ok": True, "mode": self.mode.value, "preview": icmd.label}
        if name == "skydive_run_task":
            text = str(args.get("text", "")).strip()
            req_mode = str(args.get("mode", self.mode.value))
            if req_mode not in ("dry-run", "guide"):
                return {"ok": False, "error": "MCP task execution is restricted to dry-run and guide modes"}
            wins = self.adapter.list_windows()
            hwnd = int(args["hwnd"]) if "hwnd" in args else (wins[0].hwnd if wins else 0)
            if not hwnd:
                return {"ok": False, "error": "No eligible window available"}
            ok, msg = self.controller.start_run(
                hwnd=hwnd,
                task=text,
                mode=ExecutionMode(req_mode),
                skip_consent_for_local_or_tests=(self.settings.provider in ("demo", "ollama")),
            )
            return {"ok": ok, "message": msg}
        return {"ok": False, "error": f"Unknown tool '{name}'"}


def run_mcp_stdio(use_fake: bool = False) -> int:
    """Serve MCP over stdin/stdout (JSON-RPC 2.0 lines)."""
    handler = SkydiveMCPHandler(use_fake=use_fake)
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            req = json.loads(raw)
        except json.JSONDecodeError:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
            continue
        resp = handler.handle_request(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
    return 0


def verify_bearer_auth(auth_header: str | None, expected_token: str) -> bool:
    """Constant-time bearer token check for loopback HTTP MCP mode."""
    import hmac

    if not expected_token or not auth_header:
        return False
    expected = f"Bearer {expected_token}"
    return hmac.compare_digest(auth_header.strip(), expected)


def run_mcp_http(host: str = "127.0.0.1", port: int = 8766, token: str = "", use_fake: bool = False) -> int:
    """Serve MCP over loopback HTTP with mandatory Bearer token."""
    if host not in ("127.0.0.1", "::1", "localhost"):
        raise ValueError("MCP HTTP server refuses non-loopback bind addresses for security.")
    if not token or len(token) < 16:
        raise ValueError("Set SKYDIVE_MCP_TOKEN (>=16 random chars) before starting MCP HTTP server.")
    handler = SkydiveMCPHandler(use_fake=use_fake)

    class _HTTPHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            if self.path != "/mcp":
                self.send_response(404)
                self.end_headers()
                return
            if not verify_bearer_auth(self.headers.get("Authorization"), token):
                self.send_response(401)
                self.end_headers()
                return
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8")
            req = json.loads(raw)
            resp = handler.handle_request(req) or {}
            body = json.dumps(resp).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, _fmt: str, *_args: Any) -> None:
            return

    server = HTTPServer((host, port), _HTTPHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
