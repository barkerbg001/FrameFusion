"""Regression tests for job-runner robustness (stuck jobs, deleted projects, retries)."""

from __future__ import annotations

from typing import Any

import pytest
from rest_framework.test import APIClient

from engine.runtime import check_cancelled
from studio import jobs
from studio.models import GenerationJob, Project

from .conftest import configure_ai

pytestmark = pytest.mark.django_db

KEY = "sk-or-v1-0123456789abcdef0123"  # gitleaks:allow (dummy)


def test_a_crash_before_the_handler_runs_fails_the_job(monkeypatch: pytest.MonkeyPatch) -> None:
    """Setup errors used to escape execute() and leave the job "running" forever."""
    job = GenerationJob.objects.create(kind="agent", input={"slug": "ideas"})

    def broken_writer(job: GenerationJob) -> Any:
        raise RuntimeError("event table locked")

    monkeypatch.setattr(jobs, "EventWriter", broken_writer)
    jobs.execute(job.pk)
    job.refresh_from_db()
    assert job.status == "failed"
    assert job.finished_at is not None
    assert "event table locked" in job.error["message"]


def test_a_crash_in_the_worker_thread_never_leaves_a_job_running(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job = GenerationJob.objects.create(kind="agent", status="running", input={"slug": "ideas"})

    def explode(job_id: Any) -> None:
        raise RuntimeError("database is locked")

    monkeypatch.setattr(jobs, "execute", explode)
    monkeypatch.setattr(jobs.connection, "close", lambda: None)
    jobs._execute_in_thread(job.pk)
    job.refresh_from_db()
    assert job.status == "failed"
    assert job.error["kind"] == "agent_error"


def test_deleting_a_project_stops_its_running_job(monkeypatch: pytest.MonkeyPatch) -> None:
    """The cancel flag disappeared with the cascade, so paid work kept running."""
    project = Project.objects.create()
    job = GenerationJob.objects.create(project=project, kind="chat")
    check = jobs._CancelCheck(job.pk)
    check()  # still there: no cancellation
    project.delete()
    check.last = 0.0
    with pytest.raises(jobs.RunCancelled):
        check()


def test_a_handler_that_sees_its_project_deleted_ends_quietly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = Project.objects.create()
    job = GenerationJob.objects.create(project=project, kind="agent", input={"slug": "ideas"})

    def handler(job: GenerationJob) -> dict[str, Any]:
        Project.objects.filter(pk=project.pk).delete()
        check_cancelled()  # the cancel check now sees the missing row
        return {}

    monkeypatch.setitem(jobs.HANDLERS, "agent", handler)
    monkeypatch.setattr(jobs._CancelCheck, "__init__", _no_throttle_init)
    jobs.execute(job.pk)  # must not raise
    assert not GenerationJob.objects.filter(pk=job.pk).exists()


def _no_throttle_init(self: Any, job_id: Any) -> None:
    self.job_id = job_id
    self.last = -1e9


def test_starting_a_job_rechecks_idle_inside_the_transaction(
    client: APIClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two quick submits both passed the first check; the second must now get 409."""
    from studio import views

    configure_ai(key=KEY)
    project = Project.objects.create()
    calls = {"n": 0}
    real = views._active_job

    def first_check_sees_idle(p: Project) -> GenerationJob | None:
        calls["n"] += 1
        if calls["n"] == 1:
            # Simulate another request creating a job between the two checks.
            GenerationJob.objects.create(project=p, kind="chat", status="running")
            return None
        return real(p)

    monkeypatch.setattr(views, "_active_job", first_check_sees_idle)
    response = client.post(f"/api/projects/{project.pk}/messages", {"content": "hi"}, format="json")
    assert response.status_code == 409
    assert response.json()["code"] == "job_in_progress"
    assert project.messages.count() == 0


def test_retrying_a_render_job_needs_no_ai_key(
    client: APIClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    job = GenerationJob.objects.create(kind="render", status="failed", input={"tool": "x"})
    monkeypatch.setattr(jobs, "submit", lambda retry: retry)
    response = client.post(f"/api/jobs/{job.pk}/retry")
    assert response.status_code == 202, response.json()


def test_agent_job_accepts_form_encoded_bodies(client: APIClient, settings: Any) -> None:
    configure_ai(key=KEY)
    project = Project.objects.create()
    GenerationJob.objects.create(project=project, kind="chat", status="running")
    response = client.post("/api/agents/ideas", {"topic": "Ocean facts", "project_id": project.pk})
    # Form data no longer crashes with a 500, and a busy project is respected.
    assert response.status_code == 409
    assert response.json()["code"] == "job_in_progress"
