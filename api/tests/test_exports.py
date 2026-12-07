"""Caption (SRT/VTT) and credits exports built from a finished production."""

from __future__ import annotations

import re
from typing import Any

import pytest
from rest_framework.test import APIClient

from engine.services.exports import Cue, cues_from_scenes, cues_from_words, to_srt, to_vtt
from studio.models import MediaAsset, ProductionTask, Project

pytestmark = pytest.mark.django_db

SRT_TIME = re.compile(r"^\d{2}:\d{2}:\d{2},\d{3} --> \d{2}:\d{2}:\d{2},\d{3}$")


def _words(text: str, step: float = 0.4) -> list[tuple[float, float, str]]:
    return [(i * step, (i + 1) * step, w) for i, w in enumerate(text.split())]


def test_word_cues_break_at_sentences_and_stay_short() -> None:
    cues = cues_from_words(
        _words(
            "Bees visit hundreds of flowers every single day to gather nectar. "
            "Then they fan it dry."
        )
    )
    assert [c.text for c in cues] == [
        "Bees visit hundreds of flowers",
        "every single day to gather nectar.",
        "Then they fan it dry.",
    ]
    assert all(len(c.text) <= 42 for c in cues)
    assert all(a.end <= b.start for a, b in zip(cues, cues[1:], strict=False))


def test_long_sentences_never_leave_a_single_orphan_word() -> None:
    text = "Workers fan their wings until the water evaporates."
    cues = cues_from_words(_words(text))
    assert [c.text for c in cues] == ["Workers fan their wings", "until the water evaporates."]
    assert " ".join(c.text for c in cues) == text


def test_scene_cues_follow_scene_durations() -> None:
    cues = cues_from_scenes(["One short line.", "Second scene here."], [4.0, 6.0])
    assert cues[0] == Cue(0.0, 4.0, "One short line.")
    assert cues[1].start == pytest.approx(4.0)
    assert cues[1].end == pytest.approx(10.0)


def test_srt_and_vtt_formats() -> None:
    cues = [Cue(0.0, 1.5, "Hello"), Cue(61.25, 3725.0, "World")]
    srt = to_srt(cues)
    blocks = srt.strip().split("\n\n")
    assert blocks[0].splitlines()[0] == "1"
    assert SRT_TIME.match(blocks[0].splitlines()[1])
    assert "00:01:01,250 --> 01:02:05,000" in srt
    vtt = to_vtt(cues)
    assert vtt.startswith("WEBVTT\n\n")
    assert "00:01:01.250 --> 01:02:05.000" in vtt


def _finished_project(*, narrated: bool) -> Project:
    project = Project.objects.create(title="Honey")
    image = MediaAsset.objects.create(
        project=project,
        kind="image",
        role="scene_image",
        file_name="projects/x/bee.jpg",
        display_name="bee.jpg",
        title="Honeybee on lavender",
        creator="A. Photographer",
        license="CC BY 4.0",
        license_url="https://creativecommons.org/licenses/by/4.0/",
        source_page_url="https://commons.wikimedia.org/wiki/File:Bee.jpg",
        provider="wikimedia",
        rights_status="documented",
    )
    scenes = [
        {"index": 0, "narration": "Bees gather nectar.", "on_screen_text": "Nectar"},
        {"index": 1, "narration": "They fan it dry.", "on_screen_text": "Fanning"},
    ]
    ProductionTask.objects.create(
        project=project,
        stage="script",
        specialist="script",
        status="verified",
        output={"title": "How bees make honey", "scenes": scenes},
    )
    if narrated:
        ProductionTask.objects.create(
            project=project,
            stage="narration",
            specialist="narration",
            status="verified",
            output={
                "provider": "edge",
                "voice": "en-US-EmmaMultilingualNeural",
                "words": _words("Bees gather nectar. They fan it dry."),
            },
        )
    ProductionTask.objects.create(
        project=project,
        stage="render",
        specialist="renderer",
        status="verified",
        inputs={
            "scenes": [[s["on_screen_text"], s["narration"]] for s in scenes],
            "assets": [{"scene_index": 0, "asset_id": str(image.pk)}],
            "durations": [3.0, 3.5],
            "narration": "narration-asset" if narrated else None,
            "music": None,
        },
    )
    return project


def test_captions_follow_narration_word_timings(client: APIClient) -> None:
    project = _finished_project(narrated=True)
    response = client.get(f"/api/projects/{project.pk}/exports/captions.srt")
    assert response.status_code == 200
    assert response["Content-Type"].startswith("application/x-subrip")
    assert 'filename="how-bees-make-honey-captions.srt"' in response["Content-Disposition"]
    body = response.content.decode()
    assert "1\n00:00:00,000 --> 00:00:01,200\nBees gather nectar." in body
    assert "They fan it dry." in body
    vtt = client.get(f"/api/projects/{project.pk}/exports/captions.vtt")
    assert vtt.content.decode().startswith("WEBVTT")


def test_silent_captions_use_on_screen_text_and_scene_durations(client: APIClient) -> None:
    project = _finished_project(narrated=False)
    body = client.get(f"/api/projects/{project.pk}/exports/captions.srt").content.decode()
    assert "00:00:00,000 --> 00:00:03,000\nNectar" in body
    assert "00:00:03,000 --> 00:00:06,500\nFanning" in body


def test_credits_list_licences_and_title_cards(client: APIClient) -> None:
    project = _finished_project(narrated=True)
    body = client.get(f"/api/projects/{project.pk}/exports/credits.txt").content.decode()
    assert "Scene 1: Honeybee on lavender by A. Photographer" in body
    assert "Licence: CC BY 4.0 · Source: wikimedia" in body
    assert "Source page: https://commons.wikimedia.org/wiki/File:Bee.jpg" in body
    assert "Scene 2: title card (no image)" in body
    assert "Edge TTS (Microsoft) · en-US-EmmaMultilingualNeural" in body


def test_exports_need_a_finished_render(client: APIClient) -> None:
    project = Project.objects.create()
    response = client.get(f"/api/projects/{project.pk}/exports/captions.srt")
    assert response.status_code == 409
    assert response.json()["code"] == "no_render"
    assert client.get(f"/api/projects/{project.pk}/exports/secrets.env").status_code == 404
    missing = "00000000-0000-0000-0000-000000000000"
    assert client.get(f"/api/projects/{missing}/exports/captions.srt").status_code == 404


def test_model_list_suggests_a_known_model(
    client: APIClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from providers import services
    from providers.clients.base import ModelInfo

    from .conftest import configure_ai

    configure_ai()

    class Lister:
        def list_models(self) -> list[ModelInfo]:
            return [
                ModelInfo(id="z/other", label="z"),
                ModelInfo(id="openai/gpt-4o-mini", label="m"),
            ]

    monkeypatch.setattr(services, "discovery_client", lambda provider, key: Lister())
    payload = client.get("/api/settings/providers/openrouter/models?refresh=1").json()
    assert payload["suggested"] == "openai/gpt-4o-mini"
    monkeypatch.setattr(services, "discovery_client", lambda provider, key: _Only("x/y"))
    assert (
        client.get("/api/settings/providers/openrouter/models?refresh=1").json()["suggested"]
        is None
    )


class _Only:
    def __init__(self, model_id: str) -> None:
        self.model_id = model_id

    def list_models(self) -> list[Any]:
        from providers.clients.base import ModelInfo

        return [ModelInfo(id=self.model_id, label=self.model_id)]
