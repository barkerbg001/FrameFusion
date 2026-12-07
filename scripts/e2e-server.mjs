// Starts the API with deterministic fake providers on a throwaway database
// (api/var/e2e/, wiped on every start) for scripts/e2e.mjs and UI work without keys.
// It never opens your real database: tests/e2e_server.py refuses the default path.
//
//   npm run e2e:server            API on http://127.0.0.1:8010
//   npm run e2e:web               web app on http://localhost:5180, proxied to it

import { spawn } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { venvPythonOrExit } from './python.mjs'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const apiDir = path.resolve(__dirname, '..', 'api')
const dataDir = path.join(apiDir, 'var', 'e2e')
const port = process.env.FRAMEFUSION_E2E_API_PORT || '8010'
const webPort = process.env.FRAMEFUSION_E2E_WEB_PORT || '5180'

fs.rmSync(dataDir, { recursive: true, force: true })
fs.mkdirSync(dataDir, { recursive: true })

const python = venvPythonOrExit()
const child = spawn(python, ['-m', 'tests.e2e_server', '--port', port], {
  cwd: apiDir,
  stdio: 'inherit',
  env: {
    ...process.env,
    DJANGO_DEBUG: 'true',
    FRAMEFUSION_DB_PATH: path.join(dataDir, 'framefusion-e2e.sqlite3'),
    FRAMEFUSION_OUTPUT_DIR: path.join(dataDir, 'generated'),
    FRAMEFUSION_UPLOAD_DIR: path.join(dataDir, 'uploads'),
    FRAMEFUSION_STATIC_ROOT: path.join(dataDir, 'static'),
    FRAMEFUSION_FRONTEND_ORIGINS: `http://localhost:${webPort},http://127.0.0.1:${webPort}`,
    // A fresh key per run: the e2e database is recreated every time.
    FRAMEFUSION_ENCRYPTION_KEY: randomBytes(32).toString('base64').replace(/\+/g, '-').replace(/\//g, '_'),
    PYTHONPATH: apiDir,
  },
})
child.on('exit', (code) => process.exit(code ?? 0))
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => child.kill(signal))
