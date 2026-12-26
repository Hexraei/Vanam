import { spawnSync } from 'node:child_process'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

export const repo = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..')

/**
 * Builds the TEST-ONLY project in `dir` and returns the credentials it prints. With `cards` it
 * also generates TEST-ONLY SD-card folders there and lists that folder in `[app] import_roots`.
 */
export function buildFixture(dir: string, cards?: string): Record<string, string> {
  return build('tests/fixtures/make_app_project.py', cards ? [dir, cards] : [dir])
}

/** Builds the TEST-ONLY project with detection events to review; same output as buildFixture. */
export const buildReviewFixture = (dir: string) => build('tests/fixtures/make_review_project.py', [dir])

function build(script: string, args: string[]): Record<string, string> {
  const made = spawnSync('uv', ['run', '--python', '3.11', 'python', script, ...args], { cwd: repo, encoding: 'utf8' })
  if (made.error) throw new Error(`could not start 'uv': ${made.error.message}`)
  if (made.status !== 0) throw new Error(`fixture failed:\n${made.stdout}\n${made.stderr}`)
  return Object.fromEntries(made.stdout.split(/\r?\n/).filter(Boolean)
    .map((l) => [l.slice(0, l.indexOf(':')), l.slice(l.indexOf(':') + 1).trim()]))
}
