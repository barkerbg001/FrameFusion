"""Run the real API with deterministic fakes for every paid or online service.

Used by ``scripts/e2e.mjs`` (and handy for UI work): AI providers, Edge TTS and the
image sources' HTTP layer are replaced in-process, so the whole workflow (setup guide,
chat, production, scene image search, render, QC) runs without keys or network. The
renderer and quality check are the real ones and write real MP4 files.

    python -m tests.e2e_server --port 8010

Always point ``FRAMEFUSION_DB_PATH``, ``FRAMEFUSION_OUTPUT_DIR`` and
``FRAMEFUSION_UPLOAD_DIR`` at a scratch location; the script refuses to start against
the default database so it can never touch your real projects.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import sys
import wave
from pathlib import Path
from typing import Any

FAKE_IMAGE_HOST = "images.framefusion-e2e.test"
FAKE_MODELS = {
    "openrouter": ["e2e/fake-writer", "openai/gpt-4o-mini"],
    "gemini": ["gemini-e2e-fake"],
    "anthropic": ["claude-e2e-fake"],
}
FAKE_VOICES = [
    {
        "ShortName": "en-US-EmmaMultilingualNeural",
        "FriendlyName": "Microsoft Emma Online (Natural) - English (United States)",
        "Locale": "en-US",
        "Gender": "Female",
        "Status": "GA",
        "VoiceTag": {"VoicePersonalities": ["Cheerful"], "ContentCategories": ["General"]},
    },
    {
        "ShortName": "en-GB-SoniaNeural",
        "FriendlyName": "Microsoft Sonia Online (Natural) - English (United Kingdom)",
        "Locale": "en-GB",
        "Gender": "Female",
        "Status": "GA",
        "VoiceTag": {"VoicePersonalities": ["Friendly"], "ContentCategories": ["General"]},
    },
]
SCENE_TOPICS = [
    ("Honeybee on a lavender flower", "honeybee lavender flower"),
    ("Honeycomb frame held by a beekeeper", "honeycomb frame beekeeper"),
    ("Bees fanning nectar inside the hive", "bees fanning nectar hive"),
    ("Jar of golden honey on a wooden table", "golden honey jar table"),
]


def _require_scratch_paths() -> None:
    api_dir = Path(__file__).resolve().parent.parent
    default_db = (api_dir / "var" / "framefusion.sqlite3").resolve()
    configured = os.environ.get("FRAMEFUSION_DB_PATH", "").strip()
    if not configured or Path(configured).resolve() == default_db:
        sys.exit("Set FRAMEFUSION_DB_PATH to a scratch database; the e2e server never uses yours.")
    for name in ("FRAMEFUSION_OUTPUT_DIR", "FRAMEFUSION_UPLOAD_DIR"):
        if not os.environ.get(name, "").strip():
            sys.exit(f"Set {name} to a scratch directory.")


# --- Fake AI provider --------------------------------------------------------------------


def _schema_kind(schema: dict[str, Any] | None) -> str:
    properties = (schema or {}).get("properties") or {}
    if "scene_count" in properties and "objective" in properties:
        return "brief"
    if "scenes" in properties and "hook" in properties:
        return "script"
    return "other"


def _last_user_text(request: Any) -> str:
    for message in reversed(request.messages):
        if message.role == "user" and message.content:
            return str(message.content)
    return ""


def fake_completion(request: Any) -> Any:
    from engine.llm import CompletionResult

    kind = _schema_kind(request.response_schema)
    if kind == "brief":
        text = json.dumps(
            {
                "title": "How bees make honey",
                "objective": "Explain in under a minute how bees turn nectar into honey.",
                "audience": "curious general audience",
                "tone": "warm and clear",
                "format": "narrated",
                "target_seconds": 20,
                "scene_count": len(SCENE_TOPICS),
                "needs_research": False,
                "visual_style": "real photographs, natural light",
            }
        )
    elif kind == "script":
        text = json.dumps(
            {
                "title": "How bees make honey",
                "hook": "Every spoon of honey starts with a single flower.",
                "scenes": [
                    {
                        "index": index,
                        "narration": narration,
                        "on_screen_text": label,
                        "visual_description": label,
                        "image_query": query,
                        "duration_seconds": 5,
                    }
                    for index, ((label, query), narration) in enumerate(
                        zip(
                            SCENE_TOPICS,
                            [
                                "A foraging bee visits hundreds of flowers to gather nectar.",
                                "Back at the hive, nectar is passed from bee to bee.",
                                "Workers fan their wings until the water evaporates.",
                                "What is left is honey, sealed in wax for winter.",
                            ],
                            strict=True,
                        )
                    )
                ],
                "caption": "How bees turn nectar into honey.",
                "hashtags": ["#bees", "#honey"],
            }
        )
    elif request.response_schema:
        text = "{}"
    else:
        prompt = _last_user_text(request)
        text = (
            "Here is a plan for that short:\n\n"
            "1. **Hook** – one striking image and a question.\n"
            "2. **Three scenes** – each with one clear fact.\n"
            "3. **Close** – a line that invites a replay.\n\n"
            f"You asked: _{prompt[:120]}_. Switch to **Full production** when you are ready."
        )
    return CompletionResult(text=text, provider="fake", model=request.model, input_tokens=42)


def install_fake_providers() -> None:
    from providers import services
    from providers.clients import CLIENTS
    from providers.clients.base import ConnectionResult, ModelInfo, ProviderClient

    def make(provider: str) -> type[ProviderClient]:
        real = CLIENTS[provider]

        class FakeClient(ProviderClient):
            info = real.info

            def complete(self, request: Any) -> Any:
                return fake_completion(request)

            def list_models(self) -> list[ModelInfo]:
                return [
                    ModelInfo(
                        id=model,
                        label=model,
                        supports_tools=True,
                        supports_structured_output=True,
                    )
                    for model in FAKE_MODELS[provider]
                ]

            def test_connection(self) -> ConnectionResult:
                if "invalid" in self._api_key:
                    return ConnectionResult(
                        False, f"{self.label} rejected the key.", "invalid_credentials"
                    )
                return ConnectionResult(True, f"Connected to {self.label} (e2e fake).")

        return FakeClient

    fakes = {name: make(name) for name in CLIENTS}

    def build(provider: str, api_key: str, **_: Any) -> ProviderClient:
        return fakes[provider](api_key)

    services.build_client = build  # type: ignore[assignment]
    services.discovery_client = build  # type: ignore[assignment]


# --- Fake Edge TTS -----------------------------------------------------------------------


def _silent_wav(seconds: float) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(22050)
        out.writeframes(b"\x00\x00" * int(22050 * seconds))
    return buffer.getvalue()


def install_fake_edge_tts() -> None:
    import subprocess

    import imageio_ffmpeg

    from engine.services import edge_tts_client

    def list_voices(*, refresh: bool = False) -> list[dict[str, Any]]:
        return [edge_tts_client._voice_payload(voice) for voice in FAKE_VOICES]

    def synthesize(text: str, output_path: Path, **kwargs: Any) -> Any:
        words = text.split()
        seconds = max(2.0, len(words) / 2.6)
        wav = output_path.with_suffix(".src.wav")
        wav.write_bytes(_silent_wav(seconds))
        try:
            subprocess.run(
                [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(wav)]
                + ["-codec:a", "libmp3lame", "-b:a", "64k", str(output_path)],
                check=True,
            )
        finally:
            wav.unlink(missing_ok=True)
        step = seconds / max(1, len(words))
        timings = [(i * step, (i + 1) * step, word) for i, word in enumerate(words)]
        return edge_tts_client.EdgeSpeech(
            path=output_path,
            voice=kwargs.get("voice") or edge_tts_client.DEFAULT_VOICE,
            words=timings,
            sentences=[(0.0, seconds, text)],
        )

    edge_tts_client.list_voices = list_voices
    edge_tts_client.synthesize = synthesize


# --- Fake image web ----------------------------------------------------------------------


def _jpeg(seed: str, width: int = 1080, height: int = 1920) -> bytes:
    from PIL import Image, ImageDraw

    digest = hashlib.sha256(seed.encode()).digest()
    top = tuple(digest[0:3])
    bottom = tuple(digest[3:6])
    image = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(image)
    for y in range(height):
        t = y / height
        draw.line(
            [(0, y), (width, y)],
            fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom, strict=True)),
        )
    draw.ellipse(
        (width * 0.2, height * 0.3, width * 0.8, height * 0.3 + width * 0.6),
        fill=tuple(digest[6:9]),
    )
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=85)
    return buffer.getvalue()


def _openverse_results(query: str) -> dict[str, Any]:
    results = []
    for n in range(4):
        identifier = hashlib.sha1(f"{query}:{n}".encode()).hexdigest()[:12]
        results.append(
            {
                "id": identifier,
                "title": f"{query} photo {n + 1}",
                "url": f"https://{FAKE_IMAGE_HOST}/full/{identifier}.jpg",
                "thumbnail": f"https://{FAKE_IMAGE_HOST}/thumb/{identifier}.jpg",
                "foreign_landing_url": f"https://{FAKE_IMAGE_HOST}/page/{identifier}",
                "width": 1080,
                "height": 1920,
                "filetype": "jpg",
                "creator": "E2E Fixture",
                "license": "cc0",
                "license_version": "1.0",
                "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
                "source": "e2e",
                "tags": [{"name": word} for word in query.split()],
            }
        )
    return {"results": results}


def install_fake_image_web() -> None:
    import httpx

    from engine.services.images import safe_fetch, sources

    def handle(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith(sources.OPENVERSE_URL):
            return httpx.Response(200, json=_openverse_results(request.url.params.get("q", "")))
        if request.url.host == FAKE_IMAGE_HOST:
            size = (360, 640) if "/thumb/" in url else (1080, 1920)
            return httpx.Response(
                200, content=_jpeg(request.url.path, *size), headers={"content-type": "image/jpeg"}
            )
        return httpx.Response(404, json={"error": "not available in the e2e server"})

    safe_fetch.TRANSPORT = httpx.MockTransport(handle)
    safe_fetch.resolve_host = lambda host: ["93.184.216.34"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8010)
    args = parser.parse_args()

    _require_scratch_paths()
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    os.environ.setdefault("DJANGO_DEBUG", "true")
    import django

    django.setup()
    install_fake_providers()
    install_fake_edge_tts()
    install_fake_image_web()

    from django.core.management import call_command

    call_command("migrate", verbosity=0)
    print(f"FrameFusion e2e server (fake providers) on http://127.0.0.1:{args.port}", flush=True)
    call_command("runserver", f"127.0.0.1:{args.port}", use_reloader=False)


if __name__ == "__main__":
    main()
