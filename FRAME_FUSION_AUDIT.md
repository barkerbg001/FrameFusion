# FrameFusion audit

Audit date: 2026-11-28. Starting commit: `a5de8a5`, `main`, clean working tree. Repository root:
`C:\Users\barke_l6e0e8k\Documents\GitHub\FrameFusion`. All writes stayed in this repository; nothing
was pushed, deployed or committed.

Evidence and exact commands are in [FRAME_FUSION_VERIFICATION.md](FRAME_FUSION_VERIFICATION.md).
Screenshots are in `docs/audit/screenshots/before/` (the original code) and
`docs/audit/screenshots/after/` (this change). Both were taken by the same script,
`scripts/e2e.mjs`, at the same sizes.

Status key: **verified** (exercised through its normal entry point, with output or persisted state
checked), **partially working**, **broken**, **placeholder**, **unreachable** (exists in code but has
no UI entry point), **blocked** (needs credentials, hardware or a service that wasn't available).
"→ fixed" means the row was broken and this change fixes it, with the evidence listed.

## 1. What FrameFusion is

A single-user, local web app for making 9:16 short videos with AI help (README, `docs/architecture.md`,
and the running app). The likely users are solo creators, educators and small teams who make
"faceless" explainer shorts and care about **licensed** imagery and controlling their own spend
(bring your own key). Their main job: *turn an idea into a narrated, captioned short with images they
are allowed to use, without paying for regenerations they didn't ask for.*

The promised workflow: setup guide (keys, models, voice) → describe an idea → chat with one
orchestrator (Director or Creative Partner voice) → **Full production** runs brief → research →
script → scene images (licensed sources, relevance checks, honest gaps) → narration (free Edge TTS
or ElevenLabs) → music bed → render (1080×1920 H.264/AAC MP4) → quality check. Stages are persisted,
reused and resumable. Each scene image can be replaced, followed by a render-only redo.

**Assumptions:** the audience and "primary job" are inferred from the README and the product's
defaults (licensed-only selection, no image generation, cost warnings), not from user research.
Real-provider quality, latency and cost could not be observed (no keys; see Blocked).

## 2. Baseline

| Check | Command | Result at `a5de8a5` |
| --- | --- | --- |
| API tooling | `npm run ci` | **Failed, exit 103.** `api/.venv` pointed at a Python that no longer existed (`pyvenv.cfg` home = a removed Codex runtime). Every API command printed `No Python at '…'`. The setup scripts only checked that `python.exe` existed, so `npm run setup` wouldn't repair it. |
| Web build | `npm run build` (part of `ci`) | Passed: 213.02 kB JS (71.99 kB gzip), 59.49 kB CSS, built in 2.97 s |
| Web types | `npm run typecheck:web` | Passed (10.1 s) |
| After rebuilding the venv (Python 3.13.2) | `npm run ci` | Passed: ruff clean, format clean, mypy "no issues in 76 files", no migration changes, **194 passed** in 26.1 s. Total 4 min 42 s. |
| Dependency audit (CI job) | `npm audit` / `npm audit --prefix web` | **Would fail CI.** Root: 2 critical (`shell-quote` via `concurrently`). Web: `dompurify` ≤ 3.4.16 (3 advisories; it sanitises chat Markdown), `vite` 8.0–8.1.5 (launch-editor, high) and `source-map-js` (high). |
| API start-up | `manage.py check`, 3 runs | 41.7 s / 31.8 s / 40.0 s. `django.setup()` alone took 18.7 s. |
| Main workflow | `scripts/e2e.mjs` against the fake-provider API | 12/12 steps passed on the original UI; production took 46.9 s. Screenshots: `docs/audit/screenshots/before/` |

The original broken venv was moved aside, not deleted (it's in the session scratchpad), and rebuilt
with `py -3.13 -m venv`.

## 3. Feature inventory

### 3.1 First launch and setup guide

| Feature | Entry point | Expected behaviour | Observed behaviour | Status | Evidence | User impact | Proposed improvement |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Welcome and personality | First visit → `#/onboarding` | Explains the app; pick Director or Creative Partner | As expected; progress saved per step | verified | e2e step 1; `before/01-onboarding-welcome.png` | – | – |
| Save and test an AI key | Setup → AI provider (`credentialCard`, `integrations.ts`) | Key saved encrypted and tested, shown masked | Saved, tested, "Connected to OpenRouter" (fake provider) | verified (fake provider); **blocked** for real providers | e2e step 2; `test_provider_settings.py` | – | – |
| Choose models | Setup → Models (`modelsForm`) | Pick provider and model for both routes | Started empty even with exactly one key saved, so a new user had to pick from up to hundreds of models before continuing | partially working → **fixed** | `before/failure.png` (first run), `after/03-onboarding-models.png` | Extra decisions at first run | Pre-select the only configured provider and a suggested model (`suggested` in the models API, from the configured fallback list). Shipped. |
| Narration step | Setup → Narration (`narrationPanel`) | Pick an Edge voice, preview it, save | Voice list renders (fake). A preview that finished after leaving the page played audio on another page, and the watcher leaked. | partially working → **fixed** (preview teardown); real preview **blocked** (internet) | code audit B4; `integrations.ts` `detached()` | Surprise audio; polling leak | Shipped: stop the watcher and pause when the panel is detached |
| Stock media (Pexels, Pixabay, Brave) | Setup → Stock media; Settings | Optional keys | Renders, can be skipped | partially (UI only); **blocked** (keys) | `before/04b-onboarding-stock.png` | – | – |
| Appearance | Setup → Appearance; Settings | System, dark or light | Works; light theme screenshot | verified | `after/16-settings-light-system.png` | – | – |
| Review and finish | Setup → Review | Summary, then the workspace | Works | verified | e2e step 4 | – | – |

### 3.2 Studio (dashboard)

| Feature | Entry point | Expected | Observed | Status | Evidence | Impact | Improvement |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Quick start from an idea | Studio textarea → Start project | Creates a project, sends the idea | Works; the chat reply arrives | verified | e2e step 5 | – | – |
| Project list by stage | Studio → Projects | Grouped, fast | Works. The list query joined messages × media per project before `DISTINCT` (`ProjectListView`) | partially → **fixed** | Benchmark: 132 ms → 12 ms for 200 projects × 40 messages × 12 media | Slow Studio with long histories | Shipped: per-relation subqueries |
| Orchestrator card | Studio | Show readiness | A large card that repeated the personality description from Settings and onboarding | partially (filler) → **improved** | `before/05-studio-empty.png` vs `after/05-studio-empty.png` | Pushes the projects below the fold | Shipped: one-line status strip, with "Finish setup" when a route isn't ready |
| Recent media strip | Studio | Latest videos | Works | verified | screenshots | – | – |
| `/new` route | Sidebar "+" | Creates a project and opens it | Redirected even if the user had navigated away meanwhile | partially → **fixed** | code audit B8; `main.ts` | Lost navigation | Shipped |

### 3.3 Project workspace (the main workflow)

| Feature | Entry point | Expected | Observed | Status | Evidence | Impact | Improvement |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Chat with the orchestrator | Composer (Chat) | Reply as a job, with progress | Works (fake provider) | verified (fake); **blocked** (real models) | e2e step 5; `after/06-project-chat.png` | – | – |
| Full production | Composer (Full production) → Start production | All stages, verified MP4 | Works end to end: real visual pipeline on the fake web, real render and QC. 4 scenes, 1080×1920, 15.00 s, AAC. | verified | e2e step 6; FFmpeg probe in VERIFICATION | – | – |
| Composer state after a job | Composer hint and button | Unlocks with the right hint | In production mode it kept saying "Director is working. You can cancel from Activity." after the run ended | **broken → fixed** | `before/08-production-done.png` vs `after/08-production-done.png`; e2e step "composer is ready again" | Looked stuck; users wait or reload | Shipped: the hint is always repainted |
| Double submit | Enter twice quickly | One job | `requestSubmit()` ignored the disabled button, and the server's idle check wasn't atomic, so two paid jobs could start | **broken → fixed** | `test_starting_a_job_rechecks_idle_inside_the_transaction`; `project.ts` `submitting` | Double spend | Shipped: client in-flight flag, plus a check under SQLite's IMMEDIATE write lock |
| Job runner robustness | Any job | A crash fails the job | Errors before or around the handler escaped `execute()`; the Future was discarded, the job stayed "running" forever, and the project returned 409 until restart | **broken → fixed** | `test_a_crash_before_the_handler_runs_fails_the_job`, `test_a_crash_in_the_worker_thread_never_leaves_a_job_running` | Project locked | Shipped |
| Delete project mid-job | Header trash | Stops paid work | The cascade deleted the cancel flag, so the run kept calling models and rendering | **broken → fixed** | `test_deleting_a_project_stops_its_running_job` | Spend on deleted work | Shipped: a missing job row counts as cancelled |
| Lost job / API down | Polling (`jobs.ts`) | Recover or explain | Polled forever; after a 404 the composer stayed busy | partially → **fixed** | code audit B6 | Stuck UI | Shipped: stop after about 4 minutes of failures with a message; on a 404, reload the project and unlock |
| Cancel | Activity → Cancel | Stops at the next check | Unchanged; API test covers it | verified (API tests); UI not e2e | `test_cancel_queued_job` | – | – |
| Resume / retry failed production | Failure card | Reuses verified stages | Covered by orchestrator tests; UI not driven by e2e | partially verified | `test_narration_failure_resumes_without_redoing_images` and others | – | Add a failure scenario to e2e (open) |
| Retry render job without AI keys | `POST jobs/<id>/retry` | Render needs no model | Returned 409 `not_configured` | **broken → fixed** | `test_retrying_a_render_job_needs_no_ai_key` | – | Shipped |
| Activity tab | Side panel | Stages, attempts, limitations, usage | Works | verified | `after/08-production-done.png` | – | – |
| Scenes tab | Side panel | Image, licence, rights, alternatives per scene | Works. The reason text read "…metadata only.; … (visually unverified). (visually unverified)" | partially → **fixed** | `before/09-scenes.png` vs `after/09-scenes.png`; `toolkit.py` | Noisy reasons | Shipped |
| Fill a scene gap / replace an image | Scenes → Find an image / Search again → Use for scene N | Licensed search, download, render-only redo | Works; a confirm dialog guards the paid redo | verified (fake web) | e2e step "fill a scene gap…"; `after/09b-scene-search.png`, `after/09c-after-rerender.png` | – | – |
| Google Images paste, URL, webpage, upload, title card | Scenes | Assisted, never automated | Covered by unit tests; not driven in e2e (needs the internet) | partially verified | `test_pasted_links.py`, `test_images.py` | – | – |
| Vision check | Scenes → Check with vision | One paid call | Needs a vision model | **blocked** | – | – | – |
| Exports tab | Side panel | Downloads | Videos and audio only; no captions or credits | partially → **improved** | `after/09d-exports.png` | Users had to write captions and credits by hand | Shipped: SRT, WebVTT and credits downloads |
| Personality and narration override per project | Header chips | Override, applies next turn | Unchanged; API tests | verified (API tests) | `test_personality_settings_and_project_override` | – | – |
| Rename, delete | Header | – | Unchanged | partially verified (API tests) | `test_project_crud` | – | – |
| Keyboard access | – | Shortcuts for frequent actions | Only Enter to send, tablist arrows, Escape for the mobile menu | partially → **improved** | `after/09e-shortcuts.png`; e2e step | Mouse-heavy | Shipped: `/`, `1`–`4`, Alt+C, Alt+P, Ctrl+Enter, Esc, `?` dialog, header button |
| Reload persistence | Browser reload | Same state | Works | verified | e2e step | – | – |
| Missing project | `#/projects/<unknown>` | A way back | "does not exist" plus Back to Studio | verified | `after/10-missing-project.png` | – | – |
| Phone layout (390 px) | Project header | Usable | The title collapsed to nothing and the personality chip was cut to "Default (" | **broken → fixed** | `before/15-phone-project.png` vs `after/15-phone-project.png` | Can't tell which project is open | Shipped: the header wraps |
| Toasts | Any action | Visible, not in the way | Bottom-right, covering the Send / Start production button | partially → **fixed** | `before/06-project-chat.png` | Primary action hidden for 4–9 s | Shipped: top-right, below the top bar on mobile |
| Format dropdown | Composer (Full production) | Readable | Cut off ("Let the orchestrator choos") | **broken → fixed** | `before/08-production-done.png` | – | Shipped |

### 3.4 Media, Agents, Settings, data paths

| Feature | Entry point | Expected | Observed | Status | Evidence | Impact | Improvement |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Media library | `#/media` | List, play, download, delete | Renders; delete covered by API tests | verified (render); delete via tests | `after/11-media.png`; `test_media_delete_removes_file` | – | – |
| Agents page | `#/agents` | Orchestrator and specialists, readiness | Renders | verified | `after/12-agents.png` | – | – |
| Settings sections | `#/settings/*` | All configuration | Render. An MCP section was added. | verified (render) | `after/13-settings.png` | – | – |
| Import from the multi-account DB | `npm run migrate`, Settings → Data | Backup, then import; conflicts listed | Unit tests | verified (tests) | `test_account_import.py` | – | – |
| Browser-only chat import | Settings → Data, `import_legacy_chats` | Additive, idempotent | Unit tests | verified (tests) | `test_legacy_import_is_additive_and_idempotent` | – | – |
| Tool endpoints (`pexels/*`, `wikipedia/search`, `weather`, `time`, `pokemon`, `shorts/*`, `lofi/*`, `video-producer/*`) | HTTP only | – | No UI calls them; documented as if they were app features | **unreachable** | code audit §1 | Second render pipeline to maintain | Marked "not used by the web app" in the README. Removal is open (D1). |
| `agents/status`, `POST agents/<slug>`, `GET jobs`, `chat/*` legacy, `media?project=` | HTTP only | – | No UI calls | **unreachable** | code audit §1 | – | Same. `POST agents/<slug>` fixed for form bodies and busy projects (B7). |

### 3.5 Developer and automation paths

| Feature | Entry point | Expected | Observed | Status | Evidence | Impact | Improvement |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Setup with a broken venv | `npm run setup` | Repairs it | Skipped recreation because `python.exe` existed; no Python version check (the code needs 3.12+ for PEP 695 syntax) | **broken → fixed** | `scripts/python.mjs` probes; FRAME_FUSION_VERIFICATION §3 | Every API command failed | Shipped: probe, `--clear` recreate, find Python ≥ 3.12, clear errors in every script |
| End-to-end testing | – | – | None | placeholder → **added** | `scripts/e2e.mjs`, `api/tests/e2e_server.py`, `docs/testing.md` | Regressions in UI flows went unnoticed | Shipped |
| MCP / automation | – | – | None | placeholder → **added** | `docs/mcp.md`, `test_mcp.py` | – | Shipped (see §7) |

### 3.6 File formats

| Format | Direction | Status |
| --- | --- | --- |
| MP4 (H.264 High, yuv420p, 1080×1920, 30 fps; AAC 44.1 kHz stereo) | Output | verified by FFmpeg probe and `check_video` |
| MP3 narration (Edge TTS / ElevenLabs) | Output | verified (fake synthesis writes a real MP3); real voices **blocked** |
| JPEG, PNG, WebP scene images; `.render.jpg` variant for wide images | Input and output | verified (validator tests; e2e downloads JPEG) |
| SRT and WebVTT captions, TXT credits | Output | **new**, verified (unit, API and e2e tests) |
| Legacy chats JSON | Import | verified (tests) |
| Old multi-account SQLite | Import | verified (tests) |

## 4. Accessibility, responsiveness and performance

- **Labels.** Every icon-only button has an `aria-label` (code audit), and the new ones do too.
  `confirmDialog` uses the native `<dialog>`, so focus is trapped and Escape works.
- **Live regions.** The conversation log (`role=log`, `aria-live`) had its pending card replaced
  on every ~0.9 s poll, which screen readers would likely re-announce. That was inferred from the
  DOM pattern and not tested with a screen reader. **Fixed:** the pending card is
  `aria-hidden`, and a dedicated `role=status` element changes only when the step text changes.
- **Still open:** the mobile sidebar doesn't trap focus. Onboarding and `/new` don't move focus
  to the heading on route change. The colour contrast of muted text on `--surface-2` wasn't
  measured with a tool; it was only checked by eye in the screenshots.
- **Viewports:** 1366×860 and 390×844 (phone), dark and light. The e2e asserts there is no
  horizontal overflow at 390 px.
- **Start-up:** the provider SDKs (anthropic 11 s, openai 4 s, google-genai) loaded in
  `ProvidersConfig.ready()`, and MoviePy, OpenCV and numpy loaded through the URLconf via
  `engine/agents/__init__.py` re-exporting a mostly dead `base.py`. **Fixed:** SDKs and MoviePy
  load on first use (`engine/lazy.py`), and the agents package no longer re-exports `base`.
  The before/after numbers are in VERIFICATION §5.
- **Polling payload (open, low):** `GET jobs/<id>` returns the full `input` and `result` on every
  ~1 s poll, and `production_state` loads every historical task row.

## 5. Competitors and gap matrix

Sources were accessed on 2026-11-28 through official pages. **None of the products was used
firsthand.** Everything in this section is as described by the vendor ("per source").
Unverifiable items are marked.

| Product | Type | Sources |
| --- | --- | --- |
| InVideo AI | Hosted prompt-to-video | help.invideo.io/en/articles/9974099 (replacing media), /9382192 (undo/redo). MCP mentioned only on a G2 listing (unverified). Subtitle and export articles couldn't be read. |
| Pictory | Hosted script-to-video, API, MCP | pictory.ai/academy/how-to-turn-script-into-video-pictory-ai; pictory.ai/video-caption-maker; docs.pictory.ai/api-reference/videos/render-storyboard-video; docs.pictory.ai/api-reference/jobs/get-video-render-job-by-id; docs.pictory.ai/claude-mcp/overview |
| Fliki | Hosted idea-to-video | fliki.ai/guide/frequently-asked-questions; fliki.ai/guide/whats-new/export-progress; fliki.ai/whats-new/idea-to-video; fliki.ai/whats-new/subtitle-files |
| MoneyPrinterTurbo | Open source, local, BYO key (the closest substitute) | github.com/harry0703/MoneyPrinterTurbo |
| ShortGPT | Open source, local | github.com/RayVentura/ShortGPT |
| CapCut script-to-video (adjacent) | Hosted editor | capcut.com/resource/script-to-video-with-capcut-from-script-to-an-editable-draft (search summary only) |

**Comparison, per source:**

- **Time and steps to the first result.** Pictory documents 7 steps (paste script → settings →
  layout → storyboard → edits → download) and says "minutes". Fliki: type the idea, pick
  language, tone and length, then generate, with a script preview and estimated duration
  first. MoneyPrinterTurbo: install, add keys, enter a topic. No source gives a measured
  time. FrameFusion, measured with fake providers: setup guide 4 decisions (now 3, with the
  pre-selected model), then idea → chat → Full production → MP4 in about 47–80 s on this
  machine. Real model latency would add to that and is unmeasured.
- **Captions.** Fliki has word-synced styled captions and SRT/VTT downloads. Pictory has
  automatic captions with SRT/VTT/TXT. MoneyPrinterTurbo times subtitles from Edge TTS or
  Whisper. FrameFusion burns a caption band into the video but had no caption file.
  → **SRT and VTT shipped.**
- **Per-scene media.** InVideo has four replacement routes (chat command, generative, stock,
  upload). Pictory has library, AI and uploads. FrameFusion is strong here: licensed-only
  automatic choice, honest gaps, render-only redo, and provenance kept. That's a
  differentiator; none of the sources describes licence tracking.
- **Progress and recovery.** Fliki shows export progress with notifications, and "export
  again" or duplicate-and-retry on failure. Pictory's MCP reports stage states, typical
  timings, and confirms render cost first. FrameFusion has persisted stage states and resume.
  The stuck-state bugs above undermined that and are fixed.
- **Batch.** MoneyPrinterTurbo runs up to 100 tasks from JSONL. FrameFusion does one
  project at a time.
- **Automation.** Pictory has a REST API with webhooks and a hosted MCP. MoneyPrinterTurbo
  has REST, a CLI and an agent "skill". → **Local MCP, a CLI fallback and three skills
  shipped.** Unlike Pictory's, FrameFusion's MCP intentionally can't start paid renders.

**Gap matrix** (S/M/L effort):

| # | Gap (competitor, source) | Problem solved | FrameFusion state | Proposed implementation | Effort | Dependencies | Acceptance test | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | SRT/VTT caption files (Fliki subtitle-files; Pictory caption maker) | Upload captions to platforms; edit them elsewhere | None | Build cues from narration word timings, falling back to scene durations; Exports tab and API | S | Narration word timings (already stored) | Cues within the narration timing; SRT and VTT validate | **Shipped** (`test_exports.py`, e2e) |
| 2 | Credits / attribution sidecar (none of the sources; MoneyPrinterTurbo lacks licence tracking) | Proper CC attribution when publishing | Licences stored, not exported | `credits.txt` per render | S | MediaAsset provenance | Lists creator, licence and source; flags unknown rights | **Shipped** |
| 3 | Local automation / MCP (Pictory MCP; MoneyPrinterTurbo CLI and skill) | Agents inspect and validate work | None | Stdio MCP, read-only by default, plus a CLI fallback and skills | M | – | Inspector lists tools; calls succeed; bad input is rejected | **Shipped** |
| 4 | Keyboard shortcuts (no source documents them) | Speed | Minimal | Shortcut set plus a `?` dialog, none starting paid work | S | – | e2e presses `?` and `2` | **Shipped** |
| 5 | Fewer first-run decisions (Fliki idea-to-video) | Time to the first result | Two empty dropdowns | Pre-select provider and model | S | Models API | Setup with one key gets ready routes without picking | **Shipped** |
| 6 | Burned-in, styled word captions (Fliki; MoneyPrinterTurbo) | Muted viewing | One static caption band per scene | ASS subtitles from word timings, then the FFmpeg `subtitles` filter, with style presets | M | #1 cues | Toggling captions re-runs only the render | Open |
| 7 | Edit scene text before narration and render (Pictory, InVideo, Fliki) | Fix wording without an LLM call | Only through chat or a rerun | Inline editor; the input hash invalidates narration and render | M | Task hashing | Editing scene 3 makes no model call | Open |
| 8 | Duplicate project (Fliki FAQ) | Variants without paying again | Missing | `POST projects/<id>/duplicate` copying tasks and assets | S–M | Asset references | The copy opens with stages verified | Open |
| 9 | Render progress % and finish notification (Fliki export-progress) | Long renders feel stuck | Stage events only | Parse MoviePy/FFmpeg progress into `{stage, pct}`; browser notification on opt-in | S | Job events | Percentage rises steadily; one notification | Open |
| 10 | Batch ideas (MoneyPrinterTurbo JSONL) | Several shorts per session | One at a time | Queue page; each run starts on an explicit click or one confirmed "Produce all" | M | Job concurrency | One failure doesn't block the others; nothing starts without a click | Open |
| 11 | 1:1 and 16:9 (Pictory, MoneyPrinterTurbo, CapCut) | Reuse on other platforms | 9:16 only | Render size as a project setting | M | Renderer | The same project renders at 1080×1080 | Open |

## 6. Stack assessment

| Component | Assessment | Verdict |
| --- | --- | --- |
| Django 6.1 + DRF, SQLite (WAL, IMMEDIATE) | Fits a single-user local app. Transactions are short. SQLite's IMMEDIATE mode made the atomic idle check a one-line fix. The slowness came from implementation (eager imports, the join) and was fixed in place. | **Keep / improve in place** |
| In-process thread-pool jobs | Simple and adequate for one user. Its weakness was error handling (B1), not the design. Restarts interrupt jobs; this is documented, and the jobs are marked interrupted and can be retried. A separate worker (Celery/RQ) would add a broker for no single-user gain. | **Keep / improved** |
| Provider SDKs (openai, anthropic, google-genai) | The heaviest import cost. Now lazy. | **Keep** |
| MoviePy 2 frame-by-frame render | Correct output, but slow: Python computes every pan frame. Render plus QC dominates production time (VERIFICATION §5). An FFmpeg filtergraph (`zoompan`, `overlay`, `drawtext`/ASS) would likely be several times faster, but needs careful parity work (Ken Burns pan, caption band) and would replace a verified path. There's enough evidence for a prototype, not for a swap in this change. | **Improve later** (prototype behind the same `render_timeline` interface, then compare frames) |
| OpenCV (`video_creator.py`) | Used only by the unreachable `tools/` render pipeline (D1) | **Replace or remove** together with that pipeline (open) |
| Vanilla TypeScript + Vite 8, `h()` DOM helper | Small bundle (~74 kB gzip), no framework churn. `project.ts` is ~2,000 lines in one closure, hard to test, but it works. | **Keep**; split `project.ts` by tab when it is next touched |
| Distribution: `npm run dev` (two dev servers) | Fine for developers; there's no packaged desktop build. A Tauri or Electron wrapper would need Python bundling (for example PyInstaller) and a signing story. Out of scope without a distribution requirement. | **Keep** for now |
| Dependencies | Root and web audits failed. Fixed in range: `concurrently` 10.0.7 (`shell-quote` 1.12.0), `dompurify` 3.5.0, `vite` 8.4.0. `pip-audit` wasn't run locally (CI runs it). | **Upgraded** |

## 7. Shipped: MCP server and agent skills

- `manage.py mcp_server` (`scripts/mcp.mjs`): a stdio JSON-RPC MCP server with no new
  dependencies. It has 8 read tools (`get_status`, `list_projects`, `get_project`, `get_job`,
  `list_media`, `get_captions`, `get_credits`, `check_video`) and 2 free write tools
  (`create_project`, `cancel_job`) that only exist with `--allow-writes`. Inputs are typed
  (Pydantic → JSON Schema, extra arguments rejected), results are text plus structured
  content, and expected failures come back as `isError` with a `code`. There's no
  paid-generation tool, no key output and no path input. It never calls
  `recover_interrupted_jobs`, which would have killed the API's running jobs from a second
  process (a regression test covers this).
- `manage.py mcp_call`: the same tools from the command line (fallback).
- Settings → Automation (MCP) and `docs/mcp.md`: setup, disconnect, tools, troubleshooting.
- `.claude/skills/`: `framefusion-inspect-project`, `framefusion-validate-video` (MCP plus CLI
  fallback) and `framefusion-verify-change`. Each was walked through against the e2e fixture
  (VERIFICATION §6).

## 8. Prioritised checklist

| Priority | Item | Status |
| --- | --- | --- |
| P0 | Broken venv blocks every API command; setup can't repair it | ✅ Shipped |
| P0 | CI dependency audit fails (critical/high advisories) | ✅ Shipped |
| P0 | Jobs can stay "running" forever and lock the project (B1) | ✅ Shipped + tests |
| P0 | Deleting a project doesn't stop paid work (B2) | ✅ Shipped + test |
| P0 | Double submit can start two paid jobs (B3) | ✅ Shipped + test |
| P1 | Composer says "working" after a production ends | ✅ Shipped + e2e |
| P1 | Phone header loses the title; Format dropdown clipped; toasts cover Send | ✅ Shipped + screenshots |
| P1 | 30–40 s API start-up | ✅ Shipped (see VERIFICATION §5) |
| P1 | Project list query multiplies rows | ✅ Shipped (132 → 12 ms) |
| P1 | Narration preview plays after navigation; watchers never give up | ✅ Shipped |
| P1 | Caption files and credits (gaps 1–2) | ✅ Shipped |
| P1 | First-run model choice friction (gap 5) | ✅ Shipped |
| P1 | E2E harness for the main workflow | ✅ Shipped |
| P1 | MCP server, CLI fallback, skills | ✅ Shipped |
| P2 | Keyboard shortcuts; leaner Studio; screen-reader-friendly progress | ✅ Shipped |
| P2 | Render retry needs no AI key; agent endpoint form bodies | ✅ Shipped + tests |
| P2 | Remove or retire the unreachable `tools/` render pipeline and dead `engine/agents/base.py` code (D1, D2) | Open: needs a decision on public API compatibility |
| P2 | Burned-in word captions, scene text editing, duplicate project, render %, batch, aspect ratios (gaps 6–11) | Open |
| P2 | FFmpeg filtergraph renderer prototype | Open |
| P3 | Mobile sidebar focus trap; focus on onboarding route change; contrast measurement | Open |
| P3 | Lighter job polling payloads; latest-task-only `production_state` | Open |
| P3 | Split `project.ts` by tab | Open |

## 9. Blocked or unverified

- Real AI providers (OpenRouter, Gemini, Anthropic), ElevenLabs, Pexels, Pixabay and Brave
  need the user's keys. Edge TTS, Wikimedia and Openverse need the internet, and this audit
  deliberately used fakes. Provider clients are covered only by mocked unit tests.
- Vision relevance checks need a vision-capable model.
- macOS and Linux weren't run locally; CI covers Linux.
- No screen reader was used. The live-region change is based on DOM semantics.
