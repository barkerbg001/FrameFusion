---
name: framefusion-verify-change
description: Verify a code change in the FrameFusion repository the way CI does, plus a real end-to-end run of the main workflow with fake providers (no keys, no network, no credits). Use before finishing any FrameFusion code change, when CI fails, or when the user asks to test/verify the app.
---

# Verify a FrameFusion change

## When to use

Before reporting a FrameFusion change as done, or when asked to check that the app still
works. It covers the API (Django), the web app (TypeScript) and the user-facing workflow.

## Prerequisites

- `npm install && npm run setup` done.
- If any API command fails with "api/.venv is not usable", run `npm run setup` again. It
  recreates a virtual environment whose Python was removed.
- For the e2e step: `playwright-core` (a root dev dependency) and a Chromium build, either
  `npx playwright install chromium` or `FRAMEFUSION_E2E_CHROMIUM=<path to chrome.exe>`.

## Safe scope

- Never read or print `api/.env`, `api/var/` (except `api/var/e2e/`, the throwaway e2e
  data) or `api/generated/`.
- The e2e server refuses to start on your real database, wipes `api/var/e2e/` on every
  start, and fakes every AI, narration and image-source call. Don't point it anywhere else.
- Never commit `api/var/`, screenshots from your own data, or `e2e-artifacts/` unless asked.

## Steps

1. **Static checks and tests**, as in CI:

   ```powershell
   npm run ci              # web build, ruff check + format check, mypy, migration check, pytest
   npm run typecheck:web
   ```

   Expected: `All checks passed!`, `Success: no issues found`, `No changes detected`,
   `N passed`, and `tsc` exits 0. Fix formatting with `npm run format:api`.
2. **New behaviour has a test.** API tests mock providers (`tests/conftest.py`
   `fake_providers`, `httpx.MockTransport`) and must not reach the network.
3. **End to end** (for UI or workflow changes), in three terminals:

   ```powershell
   npm run e2e:server     # API with fake providers on 127.0.0.1:8010, fresh api/var/e2e
   npm run e2e:web        # Vite on http://localhost:5180, proxied to it
   npm run e2e -- --out e2e-artifacts
   ```

   The script drives Chromium through setup, chat, a full production (real render and
   QC), filling a scene gap, re-rendering, caption and credits downloads, shortcuts,
   reload, a missing-project recovery case, and phone and light-theme layouts. It writes
   screenshots, `captions.srt`, `credits.txt` and `report.json` to `--out` and exits
   non-zero on the first failed step. Restart `e2e:server` before each run: the setup
   guide only runs on a fresh database.
4. **Look at the screenshots** for clipping, overflow and contrast at 1366×860 and
   390×844. `report.json` → `consoleErrors` lists `ERR_NAME_NOT_RESOLVED` for the fake
   image host; that is expected.

## Done when

- `npm run ci` and `npm run typecheck:web` pass.
- For UI or workflow changes, `npm run e2e` reports `N/N steps passed`, and you reviewed
  the affected screenshots.
- You report exactly what ran, what passed and anything you couldn't run (for example
  real providers, which need the user's keys).
