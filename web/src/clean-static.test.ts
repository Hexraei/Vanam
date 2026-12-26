import { mkdirSync, mkdtempSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, describe, expect, it } from 'vitest'
// @ts-expect-error plain .mjs script without types
import { cleanStatic } from '../scripts/clean-static.mjs'

const made: string[] = []
function tmp(): string {
  const d = mkdtempSync(join(tmpdir(), 'vanam-clean-'))
  made.push(d)
  return d
}
afterEach(() => { while (made.length) rmSync(made.pop()!, { recursive: true, force: true }) })

describe('clean-static', () => {
  it('spares .gitkeep and removes files and nested dirs', () => {
    const d = tmp()
    writeFileSync(join(d, '.gitkeep'), '')
    writeFileSync(join(d, 'index.html'), 'x')
    mkdirSync(join(d, 'assets', 'deep'), { recursive: true })
    writeFileSync(join(d, 'assets', 'deep', 'a.js'), 'x')
    cleanStatic(d)
    expect(readdirSync(d)).toEqual(['.gitkeep'])
  })

  it('creates the folder when missing', () => {
    const d = join(tmp(), 'app', 'static')
    cleanStatic(d)
    expect(readdirSync(d)).toEqual([])
  })
})
