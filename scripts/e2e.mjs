// End-to-end walkthrough of the primary workflow against the fake-provider API server.
// See docs/testing.md.
//
//   npm run e2e:server                          (API on 127.0.0.1:8010, fresh api/var/e2e)
//   npm run e2e:web                             (web app on http://localhost:5180)
//   npm run e2e -- --base http://localhost:5180 --out e2e-artifacts
//
// It drives a real Chromium through the setup guide, a chat turn, a full production
// (real render and quality check), filling a scene gap and re-rendering, caption and
// credits downloads, keyboard shortcuts, reload persistence and a recovery case, takes
// screenshots at desktop and phone sizes, and exits non-zero on the first failed step.
// Needs `playwright-core` and a Chromium build (`npx playwright install chromium`, or
// FRAMEFUSION_E2E_CHROMIUM=<path to chrome>).

import fs from 'node:fs'
import path from 'node:path'
import { performance } from 'node:perf_hooks'

const args = Object.fromEntries(
  process.argv.slice(2).reduce((pairs, value, index, all) => {
    if (value.startsWith('--')) pairs.push([value.slice(2), all[index + 1]?.startsWith('--') ? 'true' : (all[index + 1] ?? 'true')])
    return pairs
  }, []),
)
const BASE = (args.base ?? 'http://localhost:5180').replace(/\/$/, '')
const OUT = path.resolve(args.out ?? 'e2e-artifacts')
const ONLY_SCREENSHOTS = args['screenshots-only'] === 'true'
fs.mkdirSync(OUT, { recursive: true })

let chromium
try {
  ;({ chromium } = await import('playwright-core'))
} catch {
  console.error('playwright-core is not installed. Run `npm install` at the repository root.')
  process.exit(2)
}

const launchOptions = { headless: args.headed !== 'true' }
if (process.env.FRAMEFUSION_E2E_CHROMIUM) launchOptions.executablePath = process.env.FRAMEFUSION_E2E_CHROMIUM

const results = []
const timings = {}

function log(message) {
  process.stdout.write(`${message}\n`)
}

async function step(name, action) {
  const started = performance.now()
  try {
    await action()
    const ms = Math.round(performance.now() - started)
    results.push({ name, ok: true, ms })
    log(`  ok   ${name} (${ms} ms)`)
  } catch (error) {
    results.push({ name, ok: false, error: String(error?.message ?? error) })
    await page.screenshot({ path: path.join(OUT, 'failure.png') }).catch(() => {})
    log(`  FAIL ${name}: ${error?.message ?? error}`)
    throw error
  }
}

async function shot(page, name) {
  await page.waitForTimeout(250)
  await page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: false })
}

async function expectText(page, text, timeout = 15000) {
  await page.getByText(text, { exact: false }).first().waitFor({ state: 'visible', timeout })
}

const browser = await chromium.launch(launchOptions)
const context = await browser.newContext({ viewport: { width: 1366, height: 860 }, colorScheme: 'dark' })
const page = await context.newPage()
const consoleErrors = []
page.on('console', (message) => {
  if (message.type() === 'error') consoleErrors.push(message.text())
})
page.on('pageerror', (error) => consoleErrors.push(String(error)))

let exitCode = 0
try {
  log(`FrameFusion e2e against ${BASE}`)

  await step('first launch opens the setup guide', async () => {
    const started = performance.now()
    await page.goto(`${BASE}/`)
    await page.getByRole('heading', { name: 'Welcome to FrameFusion' }).waitFor()
    timings.firstPaintToWelcomeMs = Math.round(performance.now() - started)
    await shot(page, '01-onboarding-welcome')
  })

  await step('save and test an AI provider key', async () => {
    await page.getByRole('button', { name: /Get started/ }).click()
    await page.getByRole('heading', { name: 'Connect an AI provider' }).waitFor()
    await page.locator('#key-openrouter').fill('sk-or-v1-e2efake0000000000000000')
    const card = page.locator('form', { has: page.locator('#key-openrouter') })
    await card.getByRole('button', { name: 'Save key' }).click()
    await expectText(page, 'Connected to OpenRouter')
    await shot(page, '02-onboarding-provider')
  })

  await step('choose and save models', async () => {
    await page.getByRole('button', { name: /Continue/ }).click()
    await page.getByRole('heading', { name: 'Choose models' }).waitFor()
    const provider = page.getByLabel('Provider', { exact: true }).first()
    if ((await provider.inputValue()) === '') await provider.selectOption('openrouter')
    const model = page.getByLabel('Model', { exact: true }).first()
    await page.waitForFunction((el) => el && el.options.length > 1, await model.elementHandle())
    if ((await model.inputValue()) === '') await model.selectOption({ index: 1 })
    await page.getByRole('button', { name: 'Save models' }).click()
    await expectText(page, 'Model settings saved.')
    await shot(page, '03-onboarding-models')
  })

  await step('skip optional steps and finish', async () => {
    await page.getByRole('button', { name: /Continue/ }).click()
    for (const [heading, name] of [
      ['Choose a narration voice', '04a-onboarding-narration'],
      ['Stock footage from Pexels', '04b-onboarding-stock'],
      ['Pick a look', '04c-onboarding-appearance'],
    ]) {
      await page.getByRole('heading', { name: heading }).waitFor()
      await shot(page, name)
      await page.getByRole('button', { name: /Continue/ }).click()
    }
    await page.getByRole('heading', { name: 'Review and start' }).waitFor()
    await shot(page, '04-onboarding-review')
    await page.getByRole('button', { name: 'Go to the workspace' }).click()
    await page.getByRole('heading', { name: 'Studio' }).waitFor()
    await shot(page, '05-studio-empty')
  })

  if (!ONLY_SCREENSHOTS) {
    await step('start a project from an idea and get a chat reply', async () => {
      await page.locator('#quick-start').fill('A 20-second short on how bees make honey')
      await page.getByRole('button', { name: 'Start project' }).click()
      await page.waitForURL(/#\/projects\//)
      await expectText(page, 'Here is a plan for that short', 60000)
      await shot(page, '06-project-chat')
    })

    await step('run a full production to a verified MP4', async () => {
      const started = performance.now()
      await page.getByRole('button', { name: 'Full production' }).click()
      await page.locator('#composer-input').fill('A 20-second short on how bees make honey')
      await page.getByRole('button', { name: 'Start production' }).click()
      await shot(page, '07-production-running')
      await page.locator('video').first().waitFor({ state: 'attached', timeout: 240000 })
      timings.productionMs = Math.round(performance.now() - started)
      await shot(page, '08-production-done')
    })

    await step('composer is ready again once the production ends', async () => {
      await page.waitForFunction(() => !document.querySelector('#composer-hint')?.textContent?.includes('is working'), null, { timeout: 15000 })
    })

    await step('scenes tab lists every scene with its image or gap', async () => {
      await page.getByRole('tab', { name: 'Scenes' }).click()
      await expectText(page, 'Scene 1')
      await shot(page, '09-scenes')
    })

    await step('fill a scene gap from a licensed search and re-render', async () => {
      const find = page.getByRole('button', { name: 'Find an image' }).first()
      if (!(await find.count())) {
        log('       (every scene already has an image; skipping the gap fill)')
        return
      }
      await find.click()
      await page.getByRole('button', { name: 'Search', exact: true }).first().click()
      const use = page.getByRole('button', { name: /^Use for scene \d+$/ }).first()
      await use.waitFor({ timeout: 30000 })
      await shot(page, '09b-scene-search')
      await use.click()
      await expectText(page, 'Image saved.')
      const started = performance.now()
      await page.getByRole('button', { name: 'Re-render video' }).click()
      // Re-rendering can call paid services, so the app asks first.
      await page.getByRole('dialog').getByRole('button', { name: 'Redo' }).click()
      await page.waitForFunction(() => document.querySelector('#composer-hint')?.textContent?.includes('is working'), null, { timeout: 30000 })
      await page.waitForFunction(() => !document.querySelector('#composer-hint')?.textContent?.includes('is working'), null, { timeout: 240000 })
      timings.rerenderMs = Math.round(performance.now() - started)
      await shot(page, '09c-after-rerender')
    })

    await step('captions and credits download from the Exports tab', async () => {
      await page.getByRole('tab', { name: 'Exports' }).click()
      await expectText(page, 'Captions and credits')
      await shot(page, '09d-exports')
      const srtHref = await page.getByRole('link', { name: 'Captions (SRT)' }).getAttribute('href')
      const srt = await (await page.request.get(new URL(srtHref, BASE).toString())).text()
      if (!/^1\r?\n\d{2}:\d{2}:\d{2},\d{3} --> /.test(srt)) throw new Error(`unexpected SRT: ${srt.slice(0, 80)}`)
      fs.writeFileSync(path.join(OUT, 'captions.srt'), srt)
      const creditsHref = await page.getByRole('link', { name: 'Credits' }).getAttribute('href')
      const credits = await (await page.request.get(new URL(creditsHref, BASE).toString())).text()
      if (!credits.includes('Licence:')) throw new Error('credits list no licence')
      fs.writeFileSync(path.join(OUT, 'credits.txt'), credits)
    })

    await step('keyboard shortcuts open and close', async () => {
      await page.locator('.thread').click({ position: { x: 5, y: 5 } })
      await page.keyboard.press('?')
      await page.getByRole('heading', { name: 'Keyboard shortcuts' }).waitFor()
      await shot(page, '09e-shortcuts')
      await page.keyboard.press('Escape')
      await page.keyboard.press('2')
      await page.getByRole('tab', { name: 'Scenes', selected: true }).waitFor()
    })

    await step('project survives a reload', async () => {
      const url = page.url()
      await page.reload()
      await page.waitForURL(url)
      await expectText(page, 'Here is a plan for that short', 30000)
      await page.locator('video').first().waitFor({ state: 'attached', timeout: 30000 })
    })

    await step('recovery: a missing project shows a way back', async () => {
      await page.goto(`${BASE}/#/projects/00000000-0000-0000-0000-000000000000`)
      await expectText(page, 'does not exist')
      await shot(page, '10-missing-project')
    })
  }

  await step('media, agents and settings pages render', async () => {
    for (const [hash, heading, name] of [
      ['#/media', 'Media', '11-media'],
      ['#/agents', 'Agents', '12-agents'],
      ['#/settings', 'Settings', '13-settings'],
    ]) {
      await page.goto(`${BASE}/${hash}`)
      await page.getByRole('heading', { name: heading, exact: true }).first().waitFor()
      await shot(page, name)
    }
  })

  await step('phone-size studio and project', async () => {
    await page.setViewportSize({ width: 390, height: 844 })
    await page.goto(`${BASE}/#/`)
    await page.getByRole('heading', { name: 'Studio' }).waitFor()
    await shot(page, '14-phone-studio')
    const first = page.locator('a.project-card').first()
    if (await first.count()) {
      await first.click()
      await page.waitForURL(/#\/projects\//)
      await page.waitForTimeout(800)
      await shot(page, '15-phone-project')
    }
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    if (overflow > 1) throw new Error(`page scrolls horizontally by ${overflow}px at 390px wide`)
  })

  await step('light theme renders', async () => {
    await page.setViewportSize({ width: 1366, height: 860 })
    await page.emulateMedia({ colorScheme: 'light' })
    await page.goto(`${BASE}/#/settings`)
    await page.getByRole('heading', { name: 'Settings', exact: true }).first().waitFor()
    await shot(page, '16-settings-light-system')
  })
} catch {
  exitCode = 1
} finally {
  const report = { base: BASE, results, timings, consoleErrors }
  fs.writeFileSync(path.join(OUT, 'report.json'), JSON.stringify(report, null, 2))
  log(`\n${results.filter((r) => r.ok).length}/${results.length} steps passed; report: ${path.join(OUT, 'report.json')}`)
  if (consoleErrors.length) log(`console errors: ${consoleErrors.length} (see report)`)
  await browser.close()
}
process.exit(exitCode)
