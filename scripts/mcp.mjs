// Launches FrameFusion's local MCP server (stdio) with the api/.venv interpreter.
// Point MCP clients at this file directly (`node <repo>/scripts/mcp.mjs`), not at
// `npm run mcp`: npm prints a banner on stdout, which is reserved for the protocol.
// Pass --allow-writes to also offer create_project and cancel_job. See docs/mcp.md.
import { spawn } from 'node:child_process'
import { apiDir, venvPythonOrExit } from './python.mjs'

const python = venvPythonOrExit()
const child = spawn(python, ['manage.py', 'mcp_server', ...process.argv.slice(2)], {
  cwd: apiDir,
  stdio: 'inherit',
  env: { ...process.env, PYTHONPATH: apiDir, PYTHONUNBUFFERED: '1' },
})
child.on('exit', (code) => process.exit(code ?? 0))
child.on('error', (error) => {
  console.error(error.message)
  process.exit(1)
})
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => child.kill(signal))
