"""The local MCP server: protocol handshake, tool discovery, calls and refusals."""

from __future__ import annotations

import io
import json
from typing import Any

import pytest

from studio.management.commands.mcp_server import Server, serve
from studio.models import GenerationJob, MediaAsset, ProductionTask, Project

pytestmark = pytest.mark.django_db


def rpc(server: Server, method: str, params: dict[str, Any] | None = None, id_: int = 1) -> Any:
    reply = server.handle({"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}})
    assert reply is not None
    return reply


def call(server: Server, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
    reply = rpc(server, "tools/call", {"name": name, "arguments": arguments or {}})
    assert "result" in reply, reply
    return reply["result"]


def test_initialize_negotiates_the_protocol_version() -> None:
    server = Server(allow_writes=False)
    result = rpc(server, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}})[
        "result"
    ]
    assert result["protocolVersion"] == "2025-06-18"
    assert result["serverInfo"]["name"] == "framefusion"
    assert "tools" in result["capabilities"]
    unknown = rpc(server, "initialize", {"protocolVersion": "1999-01-01"})["result"]
    assert unknown["protocolVersion"] == "2025-11-25"
    assert server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None


def test_read_only_by_default_and_writes_are_opt_in() -> None:
    names = {t["name"] for t in rpc(Server(allow_writes=False), "tools/list")["result"]["tools"]}
    assert {"get_status", "get_project", "check_video", "get_captions"} <= names
    assert not names & {"create_project", "cancel_job"}
    tools = rpc(Server(allow_writes=True), "tools/list")["result"]["tools"]
    by_name = {t["name"]: t for t in tools}
    assert by_name["create_project"]["annotations"]["readOnlyHint"] is False
    assert by_name["get_status"]["annotations"]["readOnlyHint"] is True
    assert by_name["get_project"]["inputSchema"]["required"] == ["project_id"]
    # Nothing that would start paid work is ever offered.
    assert not any("production" in n or "chat" in n or "render" in n for n in by_name)


def test_write_tool_without_opt_in_is_rejected_with_a_hint() -> None:
    reply = rpc(Server(allow_writes=False), "tools/call", {"name": "create_project"})
    assert reply["error"]["code"] == -32602
    assert "--allow-writes" in reply["error"]["message"]


def test_status_never_reveals_keys() -> None:
    from .conftest import configure_ai

    configure_ai(key="sk-or-v1-secretsecretsecret0000")
    result = call(Server(allow_writes=False), "get_status")
    assert result["isError"] is False
    text = result["content"][0]["text"]
    assert "secretsecret" not in text
    assert result["structuredContent"]["configured_services"] == ["openrouter"]


def test_list_and_inspect_a_project() -> None:
    project = Project.objects.create(title="Tide pools")
    ProductionTask.objects.create(project=project, stage="brief", specialist="o", status="verified")
    GenerationJob.objects.create(project=project, kind="production", status="failed")
    server = Server(allow_writes=False)
    listed = call(server, "list_projects", {"query": "tide"})["structuredContent"]
    assert listed["count"] == 1
    assert listed["projects"][0]["latest_job"]["status"] == "failed"
    detail = call(server, "get_project", {"project_id": str(project.pk)})["structuredContent"]
    assert detail["title"] == "Tide pools"
    assert detail["tasks"][0]["stage"] == "brief"
    assert detail["url"].endswith(f"#/projects/{project.pk}")
    assert detail["exports_available"] is False


def test_invalid_and_missing_inputs_are_tool_errors() -> None:
    server = Server(allow_writes=False)
    bad = call(server, "get_project", {"project_id": "not-a-uuid"})
    assert bad["isError"] is True
    assert bad["structuredContent"]["code"] == "invalid_arguments"
    extra = call(server, "list_projects", {"path": "C:/Windows"})
    assert extra["isError"] is True  # unknown arguments (such as file paths) are refused
    missing = call(server, "get_project", {"project_id": "00000000-0000-0000-0000-000000000000"})
    assert missing["structuredContent"]["code"] == "not_found"
    no_render = call(server, "get_captions", {"project_id": str(Project.objects.create().pk)})
    assert no_render["structuredContent"]["code"] == "no_render"


def test_check_video_refuses_non_video_and_missing_files() -> None:
    server = Server(allow_writes=False)
    image = MediaAsset.objects.create(kind="image", file_name="a.jpg", display_name="a.jpg")
    assert call(server, "check_video", {"media_id": str(image.pk)})["structuredContent"][
        "code"
    ] == ("not_video")
    video = MediaAsset.objects.create(kind="video", file_name="gone.mp4", display_name="gone.mp4")
    assert call(server, "check_video", {"media_id": str(video.pk)})["structuredContent"][
        "code"
    ] == ("missing_file")
    escape = MediaAsset.objects.create(
        kind="video", file_name="../../api/.env", display_name="x.mp4"
    )
    assert call(server, "check_video", {"media_id": str(escape.pk)})["structuredContent"][
        "code"
    ] == ("missing_file")


def test_create_project_and_cancel_job_with_writes_allowed() -> None:
    server = Server(allow_writes=True)
    created = call(server, "create_project", {"title": "Honeybees"})["structuredContent"]
    project = Project.objects.get(pk=created["id"])
    assert project.title == "Honeybees"
    job = GenerationJob.objects.create(project=project, kind="production", status="running")
    cancelled = call(server, "cancel_job", {"job_id": str(job.pk)})["structuredContent"]
    assert cancelled["cancel_requested"] is True
    job.refresh_from_db()
    assert job.cancel_requested is True and job.status == "running"  # the runner stops it
    done = GenerationJob.objects.create(kind="chat", status="succeeded")
    assert (
        "already finished"
        in call(server, "cancel_job", {"job_id": str(done.pk)})["structuredContent"]["note"]
    )


def test_inspecting_never_marks_api_jobs_as_interrupted(monkeypatch: pytest.MonkeyPatch) -> None:
    from studio import jobs

    monkeypatch.setattr(jobs, "_recovered", False)
    project = Project.objects.create()
    running = GenerationJob.objects.create(
        project=project, kind="production", status="running", boot_id="api-process"
    )
    server = Server(allow_writes=False)
    call(server, "get_project", {"project_id": str(project.pk)})
    call(server, "get_job", {"job_id": str(running.pk)})
    call(server, "list_projects")
    running.refresh_from_db()
    assert running.status == "running"


def test_stdio_framing_parse_errors_and_unknown_methods() -> None:
    lines = [
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        "{not json",
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "resources/list"}),
        json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "x"}}),
        "",
        json.dumps({"jsonrpc": "2.0", "id": 4, "method": "ping"}),
    ]
    out = io.StringIO()
    serve(Server(allow_writes=False), io.StringIO("\n".join(lines) + "\n"), out)
    replies = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [r.get("id") for r in replies] == [1, None, 2, 3, 4]
    assert replies[1]["error"]["code"] == -32700
    assert replies[2]["error"]["code"] == -32601
    assert replies[3]["error"]["code"] == -32602
    assert replies[4]["result"] == {}


def test_cli_fallback_accepts_key_value_and_json(capsys: pytest.CaptureFixture[str]) -> None:
    from django.core.management import call_command

    project = Project.objects.create(title="Coral reefs")
    call_command("mcp_call", "get_project", f"project_id={project.pk}")
    assert json.loads(capsys.readouterr().out)["title"] == "Coral reefs"
    call_command("mcp_call", "list_projects", '{"query": "coral", "limit": 5}')
    assert json.loads(capsys.readouterr().out)["count"] == 1
    with pytest.raises(SystemExit) as missing:
        call_command("mcp_call", "get_project", "project_id=00000000-0000-0000-0000-000000000000")
    assert missing.value.code == 1
    assert json.loads(capsys.readouterr().out)["code"] == "not_found"
    with pytest.raises(SystemExit) as unknown:
        call_command("mcp_call", "create_project", "title=x")  # writes need --allow-writes
    assert unknown.value.code == 2
