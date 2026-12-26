import { spawnSync } from 'node:child_process'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

export const repo = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..')

/**
 * Builds the TEST-ONLY project in `dir` and returns the credentials it prints. With `cards` and
 * `backups` it also generates TEST-ONLY SD-card folders and registers both as `[app]` roots.
 */
export function buildFixture(dir: string, cards?: string, backups?: string): Record<string, string> {
  const extra = cards && backups ? [cards, backups] : []
  const made = spawnSync('uv', ['run', 'python', 'tests/fixtures/make_app_project.py', dir, ...extra],
    { cwd: repo, encoding: 'utf8' })
  if (made.error) throw new Error(`could not start 'uv': ${made.error.message}`)
  if (made.status !== 0) throw new Error(`fixture failed:\n${made.stdout}\n${made.stderr}`)
  return Object.fromEntries(made.stdout.split(/\r?\n/).filter(Boolean)
    .map((l) => [l.slice(0, l.indexOf(':')), l.slice(l.indexOf(':') + 1).trim()]))
}
