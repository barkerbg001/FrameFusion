# FrameFusion verification

Companion to [FRAME_FUSION_AUDIT.md](FRAME_FUSION_AUDIT.md). It lists the exact commands, their
results, the scenarios covered, screenshots and measurements. Each result is labelled
**automated** (a test or script asserts it), **manual** (run by hand and the output inspected),
**mocked** (providers replaced by fakes) or **blocked**.

## 1. Environment

- Windows 11 Pro (10.0.26300), Git Bash and PowerShell 5.1
- Node.js 22.14.0 and npm 11; Python 3.13.2 (`api/.venv`, rebuilt; see §3)
- Chromium 159 (Playwright build 1255) through `playwright-core` 1.65.1
- Every app run used a throwaway database and media folder: `api/var/e2e/` via
  `npm run e2e:server`, or the session scratchpad. Your real database, `api/.env` and
  `api/generated/` were never opened.
- The machine was under variable background load (real-time antivirus scanning was likely).
  Performance comparisons therefore alternate baseline and current runs in the same session
  and report medians.

## 2. Static checks and tests (automated)

| Command | Baseline `a5de8a5` | Final |
| --- | --- | --- |
| `npm run ci` | Exit 103: broken venv (see §3). After rebuilding the venv: exit 0, 194 passed. | **Exit 0.** `vite build` passes (218.96 kB JS, 74.65 kB gzip; 61.26 kB CSS). `ruff check`: All checks passed. `ruff format --check`: clean. mypy: no issues in 82 files. `makemigrations --check`: no changes. pytest: **221 passed**. |
| `npm run typecheck:web` | Exit 0 | **Exit 0** |
| `npm audit` (root) | 2 critical (`shell-quote` via `concurrently`) | 0 vulnerabilities |
| `npm audit --prefix web` | `dompurify`, `vite`/launch-editor, `source-map-js` advisories | 0 vulnerabilities |
| `pip-audit` | Not run locally (the CI `audit` job runs it) | Not run locally; no Python dependency changed |

The first final CI run failed on three mypy errors in the new MCP commands (an ignore code on
`TextIOWrapper.reconfigure`). They were fixed with an `isinstance` check, and the rerun above
passed.

New regression tests (27):

- `tests/test_job_runner.py` (7): a crash before the handler; a worker-thread crash; deleting
  a project stops its job; a handler that sees the deletion; an atomic idle recheck; render
  retry without an AI key; form-encoded agent requests. **Run against the original `jobs.py`
  and `views.py`, 6 failed and 1 errored. Against the fixed code all 7 pass.**
- `tests/test_exports.py` (9): word cues; balanced sentence splits (no orphan words); scene
  cues; SRT and VTT formats; narrated and silent captions through the API; credits; 409
  `no_render`, an unknown export and a missing project; the `suggested` model.
- `tests/test_mcp.py` (11): initialize and version negotiation; tool discovery; read-only
  default and write gating; no key in `get_status`; list and inspect; invalid, extra and
  unknown arguments; `check_video` refusing non-video, missing and path-escaping media;
  write tools; **an MCP process never marks API jobs as interrupted**; stdio framing
  (parse error, unknown method, unknown tool, notifications); CLI `key=value` and JSON
  arguments and exit codes.

## 3. Setup with a broken virtual environment (manual)

- Baseline: `api/.venv/pyvenv.cfg` pointed at a removed interpreter, so every
  `npm run lint:api|test:api|manage` printed `No Python at '"C:\…\codex-primary-runtime\…\python.exe'`
  and exited with 103.
- `node -e "import('./scripts/python.mjs').then(m => …)"`:
  - `probe(<broken venv python>)` → `{ok:false, error:"No Python at …"}`
  - `findSystemPython()` → `py -3.13` (3.13.2)
  - `probe('py', ['-3.10'])` → "Python 3.10.5 is too old; FrameFusion needs 3.12+"
- `node scripts/run-api-tool.mjs ruff --version` with a healthy venv → `ruff 0.17.6`.
  With a broken venv, `venvPythonOrExit()` prints "api/.venv is not usable (…). Run
  `npm run setup` to recreate it." The recreate branch (`venv --clear`) wasn't run against
  the real venv; it uses the same `run()` helper as the original create branch.

## 4. End-to-end scenarios (automated, mocked providers, real render)

Command (in three terminals): `npm run e2e:server`, `npm run e2e:web`, then
`npm run e2e -- --base http://localhost:5180 --out docs/audit/screenshots/after`
(with `FRAMEFUSION_E2E_CHROMIUM` set to the Playwright Chromium executable).

Final run: **16/16 steps passed**.

| Step | Result | Screenshot (`docs/audit/screenshots/after/`) |
| --- | --- | --- |
| First launch opens the setup guide | ok | `01-onboarding-welcome.png` |
| Save and test an AI key | ok | `02-onboarding-provider.png` |
| Models pre-selected and saved | ok | `03-onboarding-models.png` |
| Narration, stock media and appearance steps; review | ok | `04a…04c`, `04-onboarding-review.png` |
| Studio → quick start → chat reply | ok | `05-studio-empty.png`, `06-project-chat.png` |
| Full production to a verified MP4 | ok, 51.3 s | `07-production-running.png`, `08-production-done.png` |
| Composer unlocks after the production (regression for the stuck hint) | ok | – |
| Scenes tab | ok | `09-scenes.png` |
| Fill a scene gap from a licensed search, then a confirmed re-render | ok, 65.1 s | `09b-scene-search.png`, `09c-after-rerender.png` |
| Captions (SRT) and Credits download; format asserted | ok | `09d-exports.png`, `captions.srt`, `credits.txt` |
| `?` shortcuts dialog; `2` opens Scenes | ok | `09e-shortcuts.png` |
| Persistence after reload | ok | – |
| Recovery: unknown project ID | ok | `10-missing-project.png` |
| Media, Agents and Settings pages | ok | `11-media.png`, `12-agents.png`, `13-settings.png` |
| Phone 390×844: Studio and project; asserts no horizontal overflow | ok | `14-phone-studio.png`, `15-phone-project.png` |
| Light theme | ok | `16-settings-light-system.png` |

The same script against the original UI (`docs/audit/screenshots/before/`, 12 steps, before the
new steps existed) passed all 12. Comparing the before and after shots shows the fixed issues:

- the stuck "Director is working" hint (`08`);
- the clipped Format dropdown (`08`);
- the duplicated "(visually unverified)" text (`09`);
- the collapsed phone header (`15`);
- the toast covering Send (`06`);
- the large orchestrator card (`05`).

Console errors in `report.json`: 22 × `ERR_NAME_NOT_RESOLVED` from thumbnails on the fake
image host (an artefact of the harness), plus 1 × 404 from the intentional missing-project step.

**Inspected artefacts (manual):** an FFmpeg probe of both rendered MP4s showed H.264 High,
yuv420p, 1080×1920, 30 fps, AAC 44.1 kHz stereo, duration 00:00:15.00. `check_video` through
MCP: file 291 KB, resolution 1080x1920, duration 15.0 s (15.0 expected), audio present.
`captions.srt` has numbered cues with `HH:MM:SS,mmm` times following the fake narration's word
timings, and sentences split evenly (for example "Workers fan their wings" / "until the water
evaporates."). `credits.txt` lists 4 scenes, each with title, creator, CC0 1.0, licence URL
and source page, plus the narration voice.

## 5. Performance (manual measurements, same machine and venv)

| Measurement | Method | Baseline | Current |
| --- | --- | --- | --- |
| API start-up | A fresh `manage.py check` process; baseline (`git archive a5de8a5`) and current trees alternated for 4 rounds, first round discarded (`bench_start.py`) | median **23.4 s** (23.4, 24.6, 22.3) | median **6.1 s** (5.0, 6.1, 7.5) |
| Earlier baseline-only sample | `manage.py check`, 3 runs | 41.7, 31.8, 40.0 s (heavier load) | – |
| Heavy modules after `django.setup()` and `import config.urls` | `sys.modules` check | anthropic, openai, google.genai, moviepy, cv2 all loaded | none loaded |
| Project list query | 200 projects × 40 messages × 12 media, 7 runs (`bench_list.py`); identical counts asserted | median **132.3 ms** | median **12.1 ms** |
| Timeline render (4 scenes, 15 s) + QC | `bench_render.py`, alternated 3 rounds | render 59.0 / 53.4 / 55.1 s; MoviePy import 1.3–1.9 s | render 56.6 / 52.0 / 48.5 s; import 0.6–0.8 s |
| API test suite, total process wall time | `pytest -q` in both exported trees, alternated 3 rounds | 47.7 / 56.6 / 58.9 s (194 tests) | 57.0 / 51.4 / 50.1 s (221 tests) |
| Full production in e2e (fake providers) | `report.json` `productionMs` | 46.9 s (one run) | 78.7 s and 51.3 s across two runs |

Notes:

- **Render:** no regression; the difference is within run-to-run noise. Production time in
  the e2e varies with machine load (47–79 s across runs), and rendering dominates it (§6 of
  the audit).
- **Pytest's own "passed in N s"** looks slower on the current tree (for example 43 s vs
  28 s). That is an artefact, not a regression: pytest-django runs `django.setup()` before
  pytest's timer starts. At baseline the provider SDKs (about 15–20 s on this machine) loaded
  inside that untimed setup. Now they load lazily when a test module first uses them, inside
  the timed window. This was confirmed by bisection: with the provider-client files reverted,
  collection fell from ~24 s to ~4 s. Total wall time is the fair measure, and it's equal or
  better with 27 more tests.

## 6. MCP server and skills

| Check | How | Result |
| --- | --- | --- |
| Unit and protocol tests | `pytest tests/test_mcp.py` | **automated**, 11 passed |
| Real stdio process | `node scripts/mcp.mjs`, with JSON-RPC lines piped in, against the e2e database | **manual**. `initialize` → protocol 2025-06-18; `tools/list` → 8 read tools; `get_project` → 8 stages (brief…qc verified, research and music skipped), 4 scenes, `exports_available: true`; `check_video` passed; bad UUID → `isError` with `invalid_arguments`; `create_project` without `--allow-writes` → JSON-RPC -32602 with a hint. The process started and answered in 13 s in total. |
| Official tooling | `npx @modelcontextprotocol/inspector@2.17.0 --cli --connect-timeout 90000 … node scripts/mcp.mjs --method tools/list`, `tools/call --tool-name get_status`, `get_captions` (format=vtt), `get_job` with an invalid ID | **manual**. Tool list with schemas and annotations; status without keys; WebVTT captions; `isError: true` for the invalid ID. With the default 15 s connect timeout the Inspector timed out while Django started; this is documented in `docs/mcp.md`. (npm warned about engines: the Inspector asks for Node ≥ 22.23.4, and this machine has 22.14.0.) |
| CLI fallback | `npm run -s manage -- mcp_call …` in PowerShell 5.1 | **manual**. `key=value` arguments work, and UTF-8 output is correct after the fix. Exit codes: 1 for `not_found` / `invalid_arguments`, 2 for an unknown tool. |
| Skill `framefusion-inspect-project` | Followed its CLI steps in PowerShell against the e2e project | **manual**. Status → list (`query=bees`) → project (8 stages, 4 scenes CC0/documented) → job (`production succeeded`, 11 events, last "Finished") |
| Skill `framefusion-validate-video` | Followed its steps | **manual**. `check_video` passed (file, resolution, duration, audio); captions SRT with 8 cues; credits with no unknown rights → verdict "Ready" |
| Skill `framefusion-verify-change` | Its commands were the ones used in §2 and §4 | **automated** (ci, typecheck, e2e 16/16) |
| Settings → Automation (MCP) section | Typecheck and the Settings render step | Rendered; it's a static information section |

A stale path in the first skill drafts was corrected: the CLI examples used quoted JSON, which
PowerShell 5.1 strips. They now use `key=value`, and `mcp_call` gained support for it.

## 7. Platforms and viewports

- **Tested:** Windows 11; Chromium at 1366×860 (dark and light) and 390×844 (dark, mobile
  user agent not emulated, viewport only).
- **Not tested here:** macOS, Linux (CI runs Linux), Firefox and Safari, tablet sizes,
  screen readers.

## 8. Blocked or not covered

- Real AI providers, ElevenLabs, Pexels, Pixabay and Brave (need the user's keys); Edge TTS,
  Wikimedia and Openverse live (need the internet; deliberately faked); vision relevance
  checks (need a vision model).
- UI paths not driven by the e2e: cancel from Activity, resume after a failure, retry
  narration, Google Images paste, upload, title card, rename, delete, per-project narration
  override, Settings → Data imports. API and unit tests cover them where noted in the audit.
- The `npm run setup` recreate path wasn't run against the real `api/.venv` (§3).
- The production build (`vite build` output) was built by CI but served only through the
  Vite dev server during the e2e. FrameFusion has no packaged app.
