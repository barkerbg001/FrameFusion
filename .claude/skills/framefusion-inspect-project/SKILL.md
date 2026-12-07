---
name: framefusion-inspect-project
description: Inspect a FrameFusion project or job — what each production stage did, which scenes have licensed images or gaps, why a job failed, and what to do next. Use when the user asks about the state of a FrameFusion project, a failed or stuck production, scene images needing review, or "what happened to my video". Read-only; never starts paid work.
---

# Inspect a FrameFusion project

Answer "where is this video at, and what needs doing?" from FrameFusion's own records,
without spending credits.

## When to use

- "Why did my production fail?", "is it still running?", "which scenes have no image?"
- Before suggesting a rerun: find the stage that failed and what is reused.
- Reviewing image rights before publishing (pair with `framefusion-validate-video`).

## Prerequisites

- FrameFusion set up in this repo (`npm run setup` done, `api/.venv` usable).
- Either the MCP server connected (see `docs/mcp.md`; tools appear as
  `mcp__framefusion__<tool>` in Claude Code), or a shell for the CLI fallback.
- The app does **not** need to be running: both paths read the database directly.

## Safe scope

- Read-only. Use `get_status`, `list_projects`, `get_project`, `get_job`, `list_media`.
- Never start a chat, production or render, and never call the HTTP API to do so. Those
  spend the user's credits and are started by the user in the app. If work is needed,
  tell the user what to click and give them the project's `url`.
- Never open `api/.env`, `api/var/` or the SQLite file directly. No tool returns keys.

## Steps

1. **Status.** Call `get_status`. If `ready_for_production` is false, report each
   `model_routes.*.problem` and stop. Nothing can run until Settings is fixed.
2. **Find the project.** Call `list_projects` with `query` set to words from its title.
   If several match, list them (title, `updated_at`, `latest_job.status`) and ask.
3. **Inspect.** Call `get_project` with `project_id`. Read:
   - `tasks`: one entry per stage (`brief → research → script → visuals → narration →
     music → render → qc`) with `status` (`verified`, `failed`, `skipped`, `invalidated`,
     and so on), `limitations` and `error`.
   - `scenes`: `image_status` (`selected`, `awaiting_review`, `no_suitable_result`,
     `title_card`, and so on) and the chosen image's `license` and `rights_status`.
   - `latest_job`: `status` and `error.kind`. Common kinds: `narration_failed`,
     `qc_failed`, `not_configured`, `rate_limited`, `interrupted`, `cancelled`.
4. **Running or failed job.** Call `get_job` with `job_id`. The last `events` show the stage
   and the message. Pass `after_seq` to poll for new events only.
5. **Report** in this order: current state, what failed and why (quote `error.message`),
   which verified stages will be reused, and the next action with the app link.
   - Failed production: "Resume production" in the app reruns only what is missing.
   - `narration_failed`: "Retry narration" in the app; it never switches provider by
     itself.
   - Scenes with `no_suitable_result` or `awaiting_review`: open the Scenes tab, search
     again, upload or use a title card, then "Re-render video".

## CLI fallback (no MCP client)

Same tools, same output, printed as JSON:

```powershell
npm run -s manage -- mcp_call get_status
npm run -s manage -- mcp_call list_projects query=bees
npm run -s manage -- mcp_call get_project project_id=<uuid>
npm run -s manage -- mcp_call get_job job_id=<uuid> after_seq=0
```

Arguments are `key=value` pairs, which avoid shell quoting. A single JSON object or
`--args-file args.json` also works. The exit code is 1 when the tool reports an error
(for example `{"code": "not_found"}`), and 2 for an unknown tool or bad arguments.

## Expected output

A short report such as:

> **How bees make honey**: render and QC verified, 4/4 scenes with CC0 images.
> Latest production succeeded. Nothing needs review.
> Open: http://localhost:5173/#/projects/ca13…

## Done when

- The user knows the project's state, the cause of any failure (with the error message)
  and the next click, and has the project link.
- No job was started and no file outside the tools' output was read.
