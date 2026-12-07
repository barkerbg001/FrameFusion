"""Sidecar files for a finished video: captions (SRT, WebVTT) and a credits list.

Everything here is derived from what the production already recorded, so exporting
never calls a model or re-renders. Captions follow the narration's word timings when
the voice provided them (Edge TTS and ElevenLabs do), and otherwise the scene
durations the renderer used, so they line up with the MP4 either way.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

MAX_CUE_WORDS = 8
MAX_CUE_CHARS = 42
MIN_CUE_SECONDS = 0.8
SENTENCE_END = re.compile(r"[.!?…]['\"”’)]*$")


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str


def _sentences[T](items: Sequence[T], word: Callable[[T], str]) -> list[list[T]]:
    sentences: list[list[T]] = [[]]
    for item in items:
        sentences[-1].append(item)
        if SENTENCE_END.search(word(item)):
            sentences.append([])
    return [sentence for sentence in sentences if sentence]


def _balanced[T](items: list[T], word: Callable[[T], str]) -> list[list[T]]:
    """Split one sentence into the fewest cues within the limits, of similar length.

    Filling cues greedily left orphans such as a single "evaporates." on screen for a
    fraction of a second; balancing keeps every cue readable.
    """
    chars = sum(len(word(item)) + 1 for item in items) - 1
    parts = max(math.ceil(chars / MAX_CUE_CHARS), math.ceil(len(items) / MAX_CUE_WORDS), 1)
    target = chars / parts
    groups: list[list[T]] = [[]]
    length = 0
    for index, item in enumerate(items):
        size = len(word(item)) + (1 if groups[-1] else 0)
        remaining = len(items) - index
        if (
            groups[-1]
            and len(groups) < parts
            and (length + size / 2 > target or len(groups[-1]) >= MAX_CUE_WORDS)
            and remaining >= parts - len(groups)
        ):
            groups.append([])
            length = 0
            size = len(word(item))
        groups[-1].append(item)
        length += size
    return groups


def cues_from_words(words: Sequence[Sequence[Any]]) -> list[Cue]:
    """Group ``(start, end, word)`` timings into short, readable caption cues."""
    timed = [
        (float(item[0]), float(item[1]), str(item[2]).strip())
        for item in words
        if len(item) >= 3 and str(item[2]).strip()
    ]
    cues = [
        Cue(group[0][0], max(group[-1][1], group[0][0] + 0.2), " ".join(w for _, _, w in group))
        for sentence in _sentences(timed, lambda item: item[2])
        for group in _balanced(sentence, lambda item: item[2])
    ]
    return _no_overlaps(cues)


def cues_from_scenes(texts: Sequence[str], durations: Sequence[float]) -> list[Cue]:
    """Spread each scene's text evenly over that scene's time on screen."""
    cues: list[Cue] = []
    clock = 0.0
    for text, duration in zip(texts, durations, strict=False):
        chunks = [
            " ".join(group)
            for sentence in _sentences(text.split(), str)
            for group in _balanced(sentence, str)
        ]
        if chunks:
            step = duration / len(chunks)
            for i, chunk in enumerate(chunks):
                cues.append(Cue(clock + i * step, clock + (i + 1) * step, chunk))
        clock += float(duration)
    return cues


def _no_overlaps(cues: list[Cue]) -> list[Cue]:
    fixed: list[Cue] = []
    for i, cue in enumerate(cues):
        end = max(cue.end, cue.start + MIN_CUE_SECONDS)
        if i + 1 < len(cues):
            end = min(end, cues[i + 1].start)
        fixed.append(Cue(cue.start, max(end, cue.start + 0.05), cue.text))
    return fixed


def _timestamp(seconds: float, separator: str) -> str:
    millis = max(0, round(seconds * 1000))
    hours, rest = divmod(millis, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    secs, millis = divmod(rest, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{separator}{millis:03d}"


def to_srt(cues: Iterable[Cue]) -> str:
    blocks = [
        f"{n}\n{_timestamp(c.start, ',')} --> {_timestamp(c.end, ',')}\n{c.text}"
        for n, c in enumerate(cues, start=1)
    ]
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def to_vtt(cues: Iterable[Cue]) -> str:
    blocks = [f"{_timestamp(c.start, '.')} --> {_timestamp(c.end, '.')}\n{c.text}" for c in cues]
    return "WEBVTT\n\n" + "\n\n".join(blocks) + ("\n" if blocks else "")


def credits_text(
    title: str,
    scenes: Sequence[dict[str, Any]],
    *,
    narration: dict[str, Any] | None,
    music: str | None,
) -> str:
    """Plain-text credits: one entry per scene image with licence and source."""
    lines = [f"Credits for “{title}”", "Generated with FrameFusion.", ""]
    unknown: list[int] = []
    lines.append("Images")
    for scene in scenes:
        number = int(scene.get("index", 0)) + 1
        asset = scene.get("asset")
        if not asset:
            lines.append(f"  Scene {number}: title card (no image)")
            continue
        parts = [f"  Scene {number}: {asset.get('title') or asset.get('display_name') or 'Image'}"]
        if asset.get("creator"):
            parts.append(f"by {asset['creator']}")
        lines.append(" ".join(parts))
        licence = asset.get("license") or "licence not recorded"
        provider = asset.get("provider") or "unknown source"
        lines.append(f"    Licence: {licence} · Source: {provider}")
        for label, key in (
            ("Attribution", "attribution"),
            ("Licence URL", "license_url"),
            ("Source page", "source_page_url"),
        ):
            if asset.get(key):
                lines.append(f"    {label}: {asset[key]}")
        if asset.get("rights_status") == "unknown":
            unknown.append(number)
            lines.append(
                "    Rights unknown: you chose this image; check its terms before publishing."
            )
    if narration:
        lines += [
            "",
            "Narration",
            f"  {narration.get('provider', '')} · {narration.get('voice', '')}",
        ]
    if music:
        lines += ["", "Music", f"  {music}"]
    lines += [
        "",
        "Licences are reported by each source and were not verified by FrameFusion.",
    ]
    if unknown:
        scenes_list = ", ".join(str(n) for n in unknown)
        lines.append(f"Review the rights for scene(s) {scenes_list} before publishing.")
    return "\n".join(lines) + "\n"
