"""Local Model Context Protocol server over stdio.

    npm run mcp                      # read-only tools
    npm run mcp -- --allow-writes    # also create_project and cancel_job (both free)

An MCP client (Claude Code, Claude Desktop, an IDE) starts this process and talks
JSON-RPC 2.0 over stdin/stdout, one message per line. It reads the same database as the
app (api/.env), never listens on a port, and exits when the client closes stdin. Tools
are defined in ``studio.mcp_tools``. See docs/mcp.md.
"""

from __future__ import annotations

import io
import json
import logging
import sys
from typing import Any, TextIO

from django.core.management.base import BaseCommand, CommandParser
from django.db import close_old_connections

from studio import mcp_tools

SUPPORTED_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
SERVER_INFO = {"name": "framefusion", "title": "FrameFusion", "version": "0.1.0"}
INSTRUCTIONS = (
    "FrameFusion is a local short-video studio. Use get_status first, then list_projects / "
    "get_project to inspect work, get_job to follow progress, check_video to validate a "
    "rendered MP4, and get_captions / get_credits for publishing. These tools never start "
    "paid generation: the user starts chats, productions and renders in the app (the "
    "project's url)."
)

logger = logging.getLogger("framefusion.mcp")


class Server:
    def __init__(self, *, allow_writes: bool) -> None:
        self.tools = mcp_tools.available_tools(allow_writes=allow_writes)
        self.allow_writes = allow_writes

    def handle(self, message: Any) -> dict[str, Any] | None:
        """Answer one JSON-RPC message; returns None for notifications."""
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return _error(None, -32600, "Invalid request: expected a JSON-RPC 2.0 object.")
        method = message.get("method")
        msg_id = message.get("id")
        is_notification = "id" not in message
        if not isinstance(method, str):
            return None if is_notification else _error(msg_id, -32600, "Missing method.")
        params = message.get("params") or {}
        try:
            result = self._dispatch(method, params)
        except _RpcError as exc:
            return None if is_notification else _error(msg_id, exc.code, exc.message)
        except Exception:  # noqa: BLE001 - never let one request kill the server
            logger.exception("MCP request %s failed", method)
            return None if is_notification else _error(msg_id, -32603, "Internal error.")
        if is_notification:
            return None
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    def _dispatch(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if method == "initialize":
            requested = str(params.get("protocolVersion") or "")
            version = requested if requested in SUPPORTED_VERSIONS else SUPPORTED_VERSIONS[0]
            return {
                "protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": SERVER_INFO,
                "instructions": INSTRUCTIONS,
            }
        if method in ("notifications/initialized", "notifications/cancelled"):
            return {}
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": [tool.definition() for tool in self.tools.values()]}
        if method == "tools/call":
            return self._call(params)
        raise _RpcError(-32601, f"Method not found: {method}")

    def _call(self, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        tool = self.tools.get(str(name))
        if tool is None:
            hint = (
                " Write tools need the server to be started with --allow-writes."
                if name in ("create_project", "cancel_job") and not self.allow_writes
                else ""
            )
            raise _RpcError(-32602, f"Unknown tool: {name}.{hint}")
        close_old_connections()
        try:
            data = mcp_tools.call(tool, params.get("arguments"))
        except mcp_tools.ToolError as exc:
            payload = {"error": str(exc), "code": exc.code}
            return {
                "content": [{"type": "text", "text": json.dumps(payload)}],
                "structuredContent": payload,
                "isError": True,
            }
        return {
            "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, indent=1)}],
            "structuredContent": data,
            "isError": False,
        }


class _RpcError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _error(msg_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def serve(server: Server, stdin: TextIO, stdout: TextIO) -> None:
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            reply: dict[str, Any] | None = _error(None, -32700, "Parse error.")
        else:
            reply = server.handle(message)
        if reply is not None:
            stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            stdout.flush()


class Command(BaseCommand):
    help = "Run FrameFusion's local MCP server over stdio (see docs/mcp.md)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--allow-writes",
            action="store_true",
            help="Also offer create_project and cancel_job (both free).",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        # stdout carries the protocol only; anything else printed goes to stderr.
        protocol_out = sys.stdout
        sys.stdout = sys.stderr
        stdin = sys.stdin
        for stream in (protocol_out, stdin):
            if isinstance(stream, io.TextIOWrapper):
                stream.reconfigure(encoding="utf-8")
        server = Server(allow_writes=bool(options.get("allow_writes")))
        logger.info(
            "FrameFusion MCP server ready (%s tools%s)",
            len(server.tools),
            ", writes allowed" if server.allow_writes else ", read-only",
        )
        try:
            serve(server, stdin, protocol_out)
        finally:
            sys.stdout = protocol_out
