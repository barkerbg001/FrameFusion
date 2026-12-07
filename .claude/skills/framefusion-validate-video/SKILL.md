---
name: framefusion-validate-video
description: Validate a FrameFusion video before publishing — re-check the rendered MP4 (resolution, duration, audio), confirm every scene image's licence and flag unknown rights, and produce the caption (SRT/VTT) and credits files. Use when the user wants to publish, upload or hand off a FrameFusion short, or asks "is this video ready?". Free and read-only.
---

# Validate a FrameFusion video for publishing

Produce a go/no-go verdict for one rendered short, plus the captions and credits that go
with it.

## When to use

- "Is my short ready to post?", "check the video", "give me captions/credits for it".
- After a re-render, to confirm the new MP4 is good.

## Prerequisites

- A project whose `render` task is `verified` (see `framefusion-inspect-project`).
- The MCP server connected (`docs/mcp.md`), or the CLI fallback below.

## Safe scope

- Read-only and free: `check_video` re-opens the local MP4; captions and credits are
  built from recorded data. Nothing is generated or uploaded.
- Only media IDs are accepted, never paths. Files resolve inside FrameFusion's output
  directory.
- Licences are as reported by each source and were **not verified**. Say so, and never
  claim an image is cleared for commercial use.

## Steps

1. `get_project` with `project_id`. Note `videos[0].media_id` (the newest render),
   `exports_available`, the `tasks` statuses for `render` and `qc`, and every scene's
   `image`.
   - If `exports_available` is false or `render` isn't `verified`, stop. The video needs
     rendering in the app first.
2. `check_video` with that `media_id`. Pass `expect_audio: false` only for silent shorts:
   the `narration` task is `skipped` with "Silent format".
   - `passed: true` needs every check ok: `file` (non-trivial size), `resolution`
     (`1080x1920`), `duration` (within about 8% of the recorded length) and `audio`.
3. **Rights review**, from `get_project.scenes`:
   - `image: null` means a title card. That's fine, but mention it.
   - `rights_status: "unknown"`: the user supplied or approved it (upload, URL, Google
     Images link). Flag it as needing their own rights check.
   - `image_status` of `awaiting_review` or `no_suitable_result`: flag it as unresolved.
4. `get_captions` with `format` `srt` (or `vtt`), and `get_credits`. Each returns
   `file_name` and `text`. If the user wants files, write them next to where they asked,
   using `file_name`.
5. **Verdict**:
   - **Ready**: `check_video.passed`, `qc` verified, no unknown-rights or unresolved scenes.
   - **Ready with notes**: passed, but some scenes are title cards or have unknown rights.
     List them.
   - **Not ready**: any failed check. Quote its `detail`, and suggest "Re-render video" in
     the app's Scenes tab.

## CLI fallback

```powershell
npm run -s manage -- mcp_call get_project project_id=<uuid>
npm run -s manage -- mcp_call check_video media_id=<video uuid>
npm run -s manage -- mcp_call get_captions project_id=<uuid> format=srt
npm run -s manage -- mcp_call get_credits project_id=<uuid>
```

The app offers the same downloads in the project's **Exports** tab (Captions SRT/WebVTT,
Credits). Over HTTP, while the API is running, use
`GET http://127.0.0.1:8000/api/projects/<uuid>/exports/captions.srt`.

## Expected output

```text
Verdict: Ready with notes
Video: how-bees-make-honey.mp4: 1080x1920, 15.0 s, audio present (all checks passed)
Scenes: 4/4 images, CC0 1.0 (Openverse); no unknown rights
Files: how-bees-make-honey-captions.srt (8 cues), how-bees-make-honey-credits.txt
Note: licences are as reported by the sources; check them before commercial use.
```

## Done when

- Every `check_video` check is reported, and the verdict follows the rules above.
- Each unknown-rights, unresolved or title-card scene is named by number.
- The captions and credits were handed over (inline or written where the user asked).
