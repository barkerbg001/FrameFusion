"""Run one FrameFusion MCP tool from the command line and print its JSON result.

The fallback for agents and scripts without an MCP client; same tools, same checks:

    npm run -s manage -- mcp_call list_projects query=bees
    npm run -s manage -- mcp_call get_project project_id=<uuid>
    npm run -s manage -- mcp_call get_project '{"project_id": "<uuid>"}'   (bash, zsh)
    npm run -s manage -- mcp_call check_video --args-file args.json

``key=value`` pairs avoid shell quoting (PowerShell 5.1 strips the quotes inside JSON);
values that parse as JSON (numbers, true/false) are converted.

Exit code 0 on success, 1 when the tool reports an error, 2 for unknown tools or
unreadable arguments.
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandParser

from studio import mcp_tools


class Command(BaseCommand):
    help = "Run one MCP tool locally and print its JSON result (see docs/mcp.md)."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("tool", help="Tool name, e.g. get_status or get_project.")
        parser.add_argument("arguments", nargs="*", help="A JSON object, or key=value pairs.")
        parser.add_argument("--args-file", help="Read the JSON arguments from this file.")
        parser.add_argument("--allow-writes", action="store_true")

    def handle(self, *args: Any, **options: Any) -> None:
        # JSON with titles and licences; the Windows console default would garble it.
        if isinstance(sys.stdout, io.TextIOWrapper):
            sys.stdout.reconfigure(encoding="utf-8")
        tools = mcp_tools.available_tools(allow_writes=bool(options["allow_writes"]))
        tool = tools.get(options["tool"])
        if tool is None:
            self.stderr.write(f"Unknown tool {options['tool']!r}. Available: {', '.join(tools)}")
            sys.exit(2)
        try:
            arguments = _arguments(options["arguments"], options.get("args_file"))
        except ValueError as exc:
            self.stderr.write(str(exc))
            sys.exit(2)
        try:
            result = mcp_tools.call(tool, arguments)
        except mcp_tools.ToolError as exc:
            self.stdout.write(json.dumps({"error": str(exc), "code": exc.code}, indent=2))
            sys.exit(1)
        self.stdout.write(json.dumps(result, indent=2, ensure_ascii=False))


def _arguments(values: list[str], args_file: str | None) -> dict[str, Any]:
    if args_file:
        values = [Path(args_file).read_text(encoding="utf-8")]
    if len(values) == 1 and values[0].lstrip().startswith("{"):
        try:
            parsed = json.loads(values[0])
        except json.JSONDecodeError as exc:
            raise ValueError(f"Arguments are not valid JSON: {exc}") from exc
        if not isinstance(parsed, dict):
            raise ValueError("Arguments must be a JSON object.")
        return parsed
    arguments: dict[str, Any] = {}
    for value in values:
        key, sep, raw = value.partition("=")
        if not sep or not key:
            raise ValueError(f"Expected key=value, got {value!r}.")
        try:
            arguments[key] = json.loads(raw) if raw[:1] in "0123456789-tfn[{" else raw
        except json.JSONDecodeError:
            arguments[key] = raw
    return arguments
