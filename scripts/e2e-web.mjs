// Runs the Vite dev server for the e2e API (npm run e2e:server) on its own port, so it
// never mixes with `npm run dev` and your real database.
import { spawn } from 'node:child_process'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const webDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', 'web')
const port = process.env.FRAMEFUSION_E2E_WEB_PORT || '5180'
const child = spawn('npm', ['run', 'dev', '--', '--port', port, '--strictPort'], {
  cwd: webDir,
  stdio: 'inherit',
  shell: process.platform === 'win32',
  env: { ...process.env, FRAMEFUSION_PORT: process.env.FRAMEFUSION_E2E_API_PORT || '8010' },
})
child.on('exit', (code) => process.exit(code ?? 0))
