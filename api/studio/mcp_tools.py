"""Tools exposed by the local MCP server (``manage.py mcp_server``).

The tools reuse the same models, serializers and export builders as the HTTP API, and
they are deliberately limited:

* Read-only by default. ``create_project`` and ``cancel_job`` exist only when the server
  is started with ``--allow-writes``; both are free.
* Nothing that calls a model, records narration or renders is exposed. Paid work stays
  behind an explicit click in the app (see AGENTS.md), so an agent can prepare and
  inspect, and the user starts the production.
* No tool takes a file path. Media is addressed by ID and resolved inside the output
  directory with ``studio.media.generated_file``, so a client can't read other files.
* Keys are never returned: status lists which services are configured, not their keys.
* Never calls ``jobs.recover_interrupted_jobs``: from this separate process it would mark
  jobs that the API is running as interrupted.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from common.http import ApiError

from . import exports
from .media import asset_payload, generated_file
from .models import GenerationJob, MediaAsset, Project
from .serializers import production_state, project_payload, public_error

APP_URL = os.environ.get("FRAMEFUSION_APP_URL", "http://localhost:5173").rstrip("/")
MAX_EVENTS = 50


class ToolError(Exception):
    """An expected failure, reported to the client as a tool result with isError."""

    def __init__(self, message: str, code: str = "bad_request") -> None:
        super().__init__(message)
        self.code = code


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoInput(_Input):
    pass


class ListProjectsInput(_Input):
    query: str = Field(default="", max_length=120, description="Filter by words in the title.")
    limit: int = Field(default=20, ge=1, le=100)


class ProjectInput(_Input):
    project_id: uuid.UUID = Field(description="Project ID (from list_projects).")


class JobInput(_Input):
    job_id: uuid.UUID = Field(description="Job ID (from get_project's latest_job).")
    after_seq: int = Field(default=0, ge=0, description="Only events after this sequence.")


class ListMediaInput(_Input):
    project_id: uuid.UUID | None = None
    kind: Literal["video", "audio", "image"] | None = None
    limit: int = Field(default=30, ge=1, le=200)


class CaptionsInput(_Input):
    project_id: uuid.UUID
    format: Literal["srt", "vtt"] = "srt"


class CheckVideoInput(_Input):
    media_id: uuid.UUID = Field(description="ID of a video from get_project or list_media.")
    expect_audio: bool = Field(default=True, description="False for silent shorts.")


class CreateProjectInput(_Input):
    title: str = Field(min_length=1, max_length=120)


class CancelJobInput(_Input):
    job_id: uuid.UUID


@dataclass(frozen=True)
class Tool:
    name: str
    title: str
    description: str
    input_model: type[BaseModel]
    handler: Callable[[Any], dict[str, Any]]
    read_only: bool = True
    idempotent: bool = True

    def definition(self) -> dict[str, Any]:
        schema = self.input_model.model_json_schema()
        schema.pop("title", None)
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "inputSchema": schema,
            "annotations": {
                "title": self.title,
                "readOnlyHint": self.read_only,
                "destructiveHint": False,
                "idempotentHint": self.idempotent,
                "openWorldHint": False,
            },
        }


def _url(project_id: Any) -> str:
    return f"{APP_URL}/#/projects/{project_id}"


def _project(project_id: uuid.UUID) -> Project:
    project = Project.objects.filter(pk=project_id).first()
    if project is None:
        raise ToolError(f"No project with ID {project_id}. Use list_projects.", "not_found")
    return project


# --- Read tools ----------------------------------------------------------------------------


def get_status(_: NoInput) -> dict[str, Any]:
    from engine.services import narration
    from providers.services import configured_services, readiness

    routes = readiness()
    return {
        "ready_for_production": all(info["ready"] for info in routes.values()),
        "model_routes": {
            key: {k: info[k] for k in ("name", "provider_label", "model", "ready", "problem")}
            for key, info in routes.items()
        },
        "configured_services": sorted(configured_services()),
        "narration": {
            k: v
            for k, v in narration.readiness().items()
            if k in ("provider", "ready", "problem", "voice", "voice_label")
        },
        "projects": Project.objects.count(),
        "active_jobs": GenerationJob.objects.filter(status__in=GenerationJob.ACTIVE).count(),
        "app_url": APP_URL,
        "note": "Productions, chats and renders are started by the user in the app.",
    }


def list_projects(args: ListProjectsInput) -> dict[str, Any]:
    projects = Project.objects.order_by("-updated_at")
    if args.query.strip():
        projects = projects.filter(title__icontains=args.query.strip())
    items = []
    for project in projects[: args.limit]:
        latest = project.jobs.order_by("-created_at").first()
        items.append(
            {
                "id": str(project.pk),
                "title": project.title,
                "updated_at": project.updated_at.isoformat(),
                "videos": project.media.filter(kind=MediaAsset.Kind.VIDEO).count(),
                "latest_job": (
                    {"id": str(latest.pk), "kind": latest.kind, "status": latest.status}
                    if latest
                    else None
                ),
                "url": _url(project.pk),
            }
        )
    return {"projects": items, "count": len(items)}


def get_project(args: ProjectInput) -> dict[str, Any]:
    project = _project(args.project_id)
    production = production_state(project)
    images = {
        str(a.pk): a for a in MediaAsset.objects.filter(project=project, kind=MediaAsset.Kind.IMAGE)
    }
    scenes = []
    for scene in production.get("scenes", []):
        asset = images.get(str(scene.get("asset_id") or ""))
        visual = scene.get("visual") or {}
        scenes.append(
            {
                "index": scene.get("index"),
                "narration": scene.get("narration"),
                "on_screen_text": scene.get("on_screen_text"),
                "image_status": visual.get("status"),
                "image": (
                    {
                        "media_id": str(asset.pk),
                        "title": asset.title,
                        "provider": asset.provider,
                        "license": asset.license or "unknown",
                        "rights_status": asset.rights_status or "unknown",
                        "creator": asset.creator,
                    }
                    if asset
                    else None
                ),
            }
        )
    latest = project.jobs.order_by("-created_at").first()
    videos = project.media.filter(kind=MediaAsset.Kind.VIDEO).order_by("-created_at")
    payload = project_payload(project)
    return {
        "id": payload["id"],
        "title": payload["title"],
        "url": _url(project.pk),
        "personality": payload["effective_personality"],
        "messages": project.messages.count(),
        "tasks": [
            {
                k: task.get(k)
                for k in ("stage", "label", "status", "attempt", "limitations", "error")
            }
            for task in production.get("tasks", [])
        ],
        "scenes": scenes,
        "latest_job": (
            {
                "id": str(latest.pk),
                "kind": latest.kind,
                "status": latest.status,
                "error": public_error(latest.error),
            }
            if latest
            else None
        ),
        "videos": [
            {
                "media_id": str(v.pk),
                "file_name": v.display_name,
                "duration_seconds": v.duration_seconds,
                "size_bytes": v.size_bytes,
            }
            for v in videos[:10]
        ],
        "exports_available": exports.available(project),
    }


def get_job(args: JobInput) -> dict[str, Any]:
    job = GenerationJob.objects.filter(pk=args.job_id).first()
    if job is None:
        raise ToolError(f"No job with ID {args.job_id}.", "not_found")
    events = list(job.events.filter(seq__gt=args.after_seq).order_by("-seq")[:MAX_EVENTS])
    events.reverse()
    return {
        "id": str(job.pk),
        "kind": job.kind,
        "status": job.status,
        "project_id": str(job.project_id) if job.project_id else None,
        "cancel_requested": job.cancel_requested,
        "error": public_error(job.error),
        "created_at": job.created_at.isoformat(),
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        "events": [
            {
                "seq": e.seq,
                "type": e.type,
                "agent": e.agent,
                "message": e.message,
                "stage": e.data.get("stage"),
                "status": e.data.get("status"),
            }
            for e in events
        ],
        "usage": job.usage or [],
    }


def list_media(args: ListMediaInput) -> dict[str, Any]:
    media = MediaAsset.objects.order_by("-created_at")
    if args.project_id:
        media = media.filter(project=_project(args.project_id))
    if args.kind:
        media = media.filter(kind=args.kind)
    items = []
    for asset in media[: args.limit]:
        item = asset_payload(asset)
        item.pop("url", None)
        item.pop("download_url", None)
        items.append(item)
    return {"media": items, "count": len(items)}


def _export(project_id: uuid.UUID, name: str) -> dict[str, Any]:
    project = _project(project_id)
    try:
        body, content_type, filename = exports.build(project, name)
    except ApiError as exc:
        raise ToolError(exc.message, exc.code) from exc
    return {"file_name": filename, "content_type": content_type.split(";")[0], "text": body}


def get_captions(args: CaptionsInput) -> dict[str, Any]:
    return _export(args.project_id, f"captions.{args.format}")


def get_credits(args: ProjectInput) -> dict[str, Any]:
    return _export(args.project_id, "credits.txt")


def check_video(args: CheckVideoInput) -> dict[str, Any]:
    from engine.services import timeline

    asset = MediaAsset.objects.filter(pk=args.media_id).first()
    if asset is None:
        raise ToolError(f"No media with ID {args.media_id}.", "not_found")
    if asset.kind != MediaAsset.Kind.VIDEO:
        raise ToolError(f"{asset.display_name} is a {asset.kind} file, not a video.", "not_video")
    path = generated_file(asset.file_name)
    if path is None:
        raise ToolError("The video file is missing from the output directory.", "missing_file")
    expected = asset.duration_seconds or 0.0
    report = timeline.check_video(
        path, expected_seconds=expected, expect_audio=args.expect_audio, unresolved_scenes=[]
    )
    checks = [c for c in report["checks"] if c["name"] != "scene_images"]
    if not asset.duration_seconds:
        checks = [c for c in checks if c["name"] != "duration"]
    return {
        "media_id": str(asset.pk),
        "file_name": asset.display_name,
        "passed": all(c["ok"] for c in checks),
        "checks": checks,
    }


# --- Write tools (only with --allow-writes; both free) --------------------------------------


def create_project(args: CreateProjectInput) -> dict[str, Any]:
    title = args.title.strip()
    if not title:
        raise ToolError("The title can't be empty.")
    project = Project.objects.create(title=title, title_locked=True)
    return {
        "id": str(project.pk),
        "title": project.title,
        "url": _url(project.pk),
        "next": "Open the URL to chat with the orchestrator and start the production.",
    }


def cancel_job(args: CancelJobInput) -> dict[str, Any]:
    job = GenerationJob.objects.filter(pk=args.job_id).first()
    if job is None:
        raise ToolError(f"No job with ID {args.job_id}.", "not_found")
    if job.status in GenerationJob.ACTIVE:
        # The same flag the app's Cancel button sets; the API's job runner stops at its
        # next cancellation check.
        GenerationJob.objects.filter(pk=job.pk, status__in=GenerationJob.ACTIVE).update(
            cancel_requested=True
        )
        job.refresh_from_db()
        return {"id": str(job.pk), "status": job.status, "cancel_requested": True}
    return {
        "id": str(job.pk),
        "status": job.status,
        "cancel_requested": job.cancel_requested,
        "note": "The job had already finished; nothing to cancel.",
    }


READ_TOOLS = [
    Tool(
        "get_status",
        "FrameFusion status",
        "Whether FrameFusion is set up for a production: model routes, configured services "
        "(names only, never keys), narration, project and active-job counts.",
        NoInput,
        get_status,
    ),
    Tool(
        "list_projects",
        "List projects",
        "Projects, most recently updated first, with their latest job and an app link.",
        ListProjectsInput,
        list_projects,
    ),
    Tool(
        "get_project",
        "Inspect a project",
        "A project's production stages, scenes with image licence and rights, the latest job "
        "and rendered videos. Use it to see what is done, what failed and what needs review.",
        ProjectInput,
        get_project,
    ),
    Tool(
        "get_job",
        "Job progress",
        "Status, error and progress events of a background job (chat, production, render).",
        JobInput,
        get_job,
    ),
    Tool(
        "list_media",
        "List media",
        "Rendered videos, narration, music and scene images with provenance.",
        ListMediaInput,
        list_media,
    ),
    Tool(
        "get_captions",
        "Captions for a video",
        "SRT or WebVTT captions of the project's latest verified render, timed to the "
        "narration. Free: built from recorded data.",
        CaptionsInput,
        get_captions,
    ),
    Tool(
        "get_credits",
        "Credits for a video",
        "Plain-text credits: each scene image's title, creator, licence and source, plus the "
        "narration voice. Flags images whose rights are unknown.",
        ProjectInput,
        get_credits,
    ),
    Tool(
        "check_video",
        "Validate a rendered video",
        "Re-opens a rendered MP4 and checks size, 1080x1920 resolution, duration and the "
        "audio track. Runs locally and is free.",
        CheckVideoInput,
        check_video,
    ),
]

WRITE_TOOLS = [
    Tool(
        "create_project",
        "Create a project",
        "Creates an empty project with a title and returns its app link. Free: nothing is "
        "generated. The user chats and starts the production in the app.",
        CreateProjectInput,
        create_project,
        read_only=False,
        idempotent=False,
    ),
    Tool(
        "cancel_job",
        "Cancel a job",
        "Asks a queued or running job to stop (the same as the app's Cancel button). Stops "
        "further spending; finished work is kept.",
        CancelJobInput,
        cancel_job,
        read_only=False,
    ),
]


def available_tools(*, allow_writes: bool) -> dict[str, Tool]:
    tools = READ_TOOLS + (WRITE_TOOLS if allow_writes else [])
    return {tool.name: tool for tool in tools}


def call(tool: Tool, arguments: dict[str, Any] | None) -> dict[str, Any]:
    """Validate arguments and run a tool. Raises ToolError for expected failures."""
    try:
        parsed = tool.input_model.model_validate(arguments or {})
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in err['loc']) or 'arguments'}: {err['msg']}"
            for err in exc.errors()
        )
        raise ToolError(
            f"Invalid arguments for {tool.name}: {problems}", "invalid_arguments"
        ) from exc
    return tool.handler(parsed)
