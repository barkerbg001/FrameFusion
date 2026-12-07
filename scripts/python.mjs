// Finds and checks the Python interpreters the root scripts use.
//
// A virtual environment keeps working only while the interpreter it was created from
// exists. When that interpreter is removed or upgraded, api/.venv/Scripts/python.exe
// is still there but every command fails with "No Python at ...". These helpers
// probe the interpreter instead of trusting that the file exists.

import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
export const apiDir = path.resolve(__dirname, '..', 'api')
export const venvDir = path.join(apiDir, '.venv')
const isWin = process.platform === 'win32'
export const venvPython = isWin
  ? path.join(venvDir, 'Scripts', 'python.exe')
  : path.join(venvDir, 'bin', 'python')

export const MIN_PYTHON = [3, 12]

/** Returns `{ ok, version, error }` for `command args… -c <version probe>`. */
export function probe(command, args = []) {
  const result = spawnSync(
    command,
    [...args, '-c', 'import sys; print("%d.%d.%d" % sys.version_info[:3])'],
    { encoding: 'utf8', windowsHide: true },
  )
  if (result.error || result.status !== 0) {
    const detail = (result.stderr || result.error?.message || '').trim().split(/\r?\n/).pop()
    return { ok: false, version: null, error: detail || `exit code ${result.status}` }
  }
  const version = result.stdout.trim()
  const [major, minor] = version.split('.').map(Number)
  const recent = major > MIN_PYTHON[0] || (major === MIN_PYTHON[0] && minor >= MIN_PYTHON[1])
  return recent
    ? { ok: true, version, error: null }
    : { ok: false, version, error: `Python ${version} is too old; FrameFusion needs ${MIN_PYTHON.join('.')}+` }
}

/** State of api/.venv: 'missing', 'broken' (with reason) or 'ok'. */
export function venvState() {
  if (!fs.existsSync(venvPython)) return { state: 'missing' }
  const check = probe(venvPython)
  return check.ok ? { state: 'ok', version: check.version } : { state: 'broken', reason: check.error }
}

/** The venv interpreter, or exits with instructions when it is missing or broken. */
export function venvPythonOrExit() {
  const venv = venvState()
  if (venv.state === 'ok') return venvPython
  if (venv.state === 'missing') {
    console.error('api/.venv does not exist yet. Run `npm run setup` first.')
  } else {
    console.error(
      `api/.venv is not usable (${venv.reason}). This happens when the Python it was created ` +
        'from has been removed or upgraded. Run `npm run setup` to recreate it.',
    )
  }
  process.exit(1)
}

/** A system Python >= 3.12 to create the venv with, as `[command, args]`. */
export function findSystemPython() {
  const candidates = []
  if (process.env.FRAMEFUSION_PYTHON) candidates.push([process.env.FRAMEFUSION_PYTHON, []])
  if (isWin) {
    candidates.push(['py', ['-3.13']], ['py', ['-3.12']], ['python', []], ['py', ['-3']])
  } else {
    candidates.push(['python3.13', []], ['python3.12', []], ['python3', []], ['python', []])
  }
  const tried = []
  for (const [command, args] of candidates) {
    const check = probe(command, args)
    if (check.ok) return { command, args, version: check.version }
    tried.push(`${[command, ...args].join(' ')}: ${check.error}`)
  }
  return { command: null, args: [], tried }
}
