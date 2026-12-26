import { spawn, spawnSync, type ChildProcess } from 'node:child_process'
import { mkdtempSync, rmSync } from 'node:fs'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { buildFixture, repo } from './fixture'

const win = process.platform === 'win32'

function freePort(): Promise<number> {
  return new Promise((ok, fail) => {
    const s = createServer()
    s.once('error', fail)
    s.listen(0, '127.0.0.1', () => {
      const { port } = s.address() as { port: number }
      s.close(() => ok(port))
    })
  })
}

/** Stops only the process we started, and its children. */
function killTree(child: ChildProcess): void {
  if (child.pid === undefined || child.exitCode !== null) return
  if (win) spawnSync('taskkill', ['/pid', String(child.pid), '/T', '/F'], { stdio: 'ignore' })
  else {
    try { process.kill(-child.pid, 'SIGTERM') } catch { /* already gone */ }
  }
}

async function ready(port: number, child: ChildProcess, log: () => string): Promise<void> {
  const until = Date.now() + 60_000
  while (Date.now() < until) {
    if (child.exitCode !== null) throw new Error(`vanam serve exited early:\n${log()}`)
    try {
      // Any answer will do: 401 means the server is up and asks for a sign-in.
      const r = await fetch(`http://127.0.0.1:${port}/api/session`)
      if (r.status === 401) return
    } catch { /* not up yet */ }
    await new Promise((r) => setTimeout(r, 250))
  }
  throw new Error(`vanam serve did not become ready:\n${log()}`)
}

export default async function globalSetup(): Promise<() => Promise<void>> {
  // The space is deliberate: a project path with spaces must work everywhere.
  const base = mkdtempSync(join(tmpdir(), 'vanam e2e '))
  const dir = join(base, 'project')
  const cards = join(base, 'cards')
  const creds = buildFixture(dir, cards)
  const port = await freePort()
  let out = ''
  const child = spawn('uv', ['run', '--python', '3.11', 'vanam', '-p', dir, 'serve', '--port', String(port)],
    { cwd: repo, detached: !win, stdio: ['ignore', 'pipe', 'pipe'] })
  child.stdout?.on('data', (d) => { out += d })
  child.stderr?.on('data', (d) => { out += d })
  const teardown = async () => {
    killTree(child)
    await new Promise((r) => setTimeout(r, 500))
    try { rmSync(base, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }) } catch { /* temp */ }
  }
  try {
    await ready(port, child, () => out)
  } catch (e) {
    await teardown()
    throw e
  }
  process.env.E2E_PORT = String(port)
  process.env.E2E_USER = creds.username
  process.env.E2E_PASSWORD = creds.password
  process.env.E2E_PROTECTION_USER = creds.protection_username
  process.env.E2E_PROTECTION_PASSWORD = creds.protection_password
  process.env.E2E_RANGER_USER = creds.ranger_username
  process.env.E2E_RANGER_PASSWORD = creds.ranger_password
  process.env.E2E_OFFICER_USER = creds.officer_username
  process.env.E2E_OFFICER_PASSWORD = creds.officer_password
  process.env.E2E_CARDS = cards
  process.env.E2E_BACKUP_ROOT = join(base, 'backup-root')
  return teardown
}
