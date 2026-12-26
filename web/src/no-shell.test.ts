// @vitest-environment node
import { mkdtempSync, existsSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { buildFixture } from '../e2e/fixture'

const web = resolve(__dirname, '..')

describe('scripts that start other programs', () => {
  it.each(['scripts/gen-api.mjs', 'e2e/fixture.ts', 'e2e/global-setup.ts'])(
    '%s passes arguments as a list, never through a shell', (file) => {
      expect(readFileSync(join(web, file), 'utf8')).not.toMatch(/\bshell\s*:|\bexec(?:Sync)?\(/)
    })

  it('the e2e project builder works in a folder with spaces', () => {
    const base = mkdtempSync(join(tmpdir(), 'vanam with spaces '))
    try {
      const dir = join(base, 'my project')
      const creds = buildFixture(dir)
      expect(creds).toMatchObject({ username: 'admin' })
      expect(existsSync(join(dir, 'vanam.sqlite'))).toBe(true)
    } finally {
      rmSync(base, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 })
    }
  }, 60_000)
})
