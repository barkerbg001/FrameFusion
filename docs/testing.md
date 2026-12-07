# Testing FrameFusion

## Unit and API tests (CI)

```powershell
npm run ci              # web build, ruff check + format check, mypy, migration check, pytest
npm run typecheck:web
```

Tests never reach the network. Providers are replaced with `fake_providers`
(`api/tests/conftest.py`), image sources with `httpx.MockTransport` (the `web` fixture),
and Edge TTS and ElevenLabs are mocked.

## End-to-end walkthrough (real browser, fake providers)

`api/tests/e2e_server.py` runs the real API with deterministic fakes for everything that
costs money or needs the internet:

- **AI providers:** key tests pass (a key containing `invalid` fails), models are listed,
  the brief and script come back as fixed JSON, and chat replies with a short plan.
- **Edge TTS:** a fixed voice list. Synthesis writes a real (silent) MP3 with word timings.
- **Image sources:** the safe fetcher's HTTP transport serves Openverse-style search results
  and generated JPEGs from a fake host.

The visual specialist's pipeline, the narration bookkeeping, the timeline renderer and the
quality check are the real ones, so a run produces a real 1080×1920 MP4.

```powershell
npm run e2e:server      # API on 127.0.0.1:8010; wipes and recreates api/var/e2e/ each start
npm run e2e:web         # web app on http://localhost:5180, proxied to the e2e API
npm run e2e -- --out e2e-artifacts
```

`scripts/e2e.mjs` needs `playwright-core` (a root dev dependency) and a Chromium build:
run `npx playwright install chromium`, or set `FRAMEFUSION_E2E_CHROMIUM` to a Chrome or
Chromium executable. It checks:

1. first launch opens the setup guide; save and test a key; models are pre-selected and
   saved; optional steps; review;
2. a project from the Studio quick start, with a chat reply;
3. a full production to a verified MP4; the composer unlocks when it ends;
4. the Scenes tab; filling a scene gap from a licensed search; a confirmed re-render;
5. caption (SRT) and credits downloads from the Exports tab, checked for format;
6. the keyboard shortcuts dialog and number keys;
7. persistence after a reload, and a missing-project recovery page;
8. the Media, Agents and Settings pages; a phone-size layout with no horizontal overflow;
   the light theme.

It writes screenshots, `captions.srt`, `credits.txt` and `report.json` (step timings and
console errors) to `--out`. It exits non-zero on the first failed step and saves
`failure.png`. Restart `npm run e2e:server` before each run: the setup guide only appears on
a fresh database. `ERR_NAME_NOT_RESOLVED` console errors come from the fake image host's
thumbnails and are expected.

The e2e server refuses to start unless `FRAMEFUSION_DB_PATH`, `FRAMEFUSION_OUTPUT_DIR` and
`FRAMEFUSION_UPLOAD_DIR` point somewhere other than your real data. `npm run e2e:server`
sets all three to `api/var/e2e/`.

## What this doesn't cover

Real provider behaviour (model quality, rate limits, billing), Edge TTS and ElevenLabs
audio, and live image sources need your own keys and network. Try them by hand in
`npm run dev`.
