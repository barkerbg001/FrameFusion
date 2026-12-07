import { spawnSync } from 'node:child_process'
import { apiDir, venvPythonOrExit } from './python.mjs'

const toolArgs = process.argv.slice(2)
if (toolArgs.length === 0) {
  console.error('Usage: node scripts/run-api-tool.mjs <command> [args…]')
  process.exit(1)
}

// Run tools through the venv interpreter so they never pick up a global install.
const python = venvPythonOrExit()
const [command, ...args] = toolArgs
const pythonArgs = command === 'manage' ? ['manage.py', ...args] : ['-m', command, ...args]
const result = spawnSync(python, pythonArgs, {
  cwd: apiDir,
  stdio: 'inherit',
  env: {
    ...process.env,
    PYTHONPATH: apiDir,
  },
})

if (result.error) {
  console.error(`Could not run ${python}: ${result.error.message}`)
}
process.exit(result.status ?? 1)
