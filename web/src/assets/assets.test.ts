// @vitest-environment node
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { dirname, extname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import * as manifest from './manifest'

const here = dirname(fileURLToPath(import.meta.url))
const webRoot = resolve(here, '..', '..')
const srcRoot = resolve(webRoot, 'src')
const builtRoot = resolve(webRoot, '..', 'src', 'vanam', 'app', 'static')

const REQUIRED = [
  'logo',
  'sdCard', 'burstPhotographs', 'wildlifePaw', 'archiveBox', 'reportBarChart',
  'branchingModelTree', 'chevronDown', 'chevronRight', 'panel', 'notificationBell',
  'searchMagnifier', 'capture', 'camera', 'trailCamera', 'history', 'trail', 'pawPrint',
  'mountainPeak', 'check', 'invite', 'flowIntoSelection',
  'terrain', 'surveyGuides', 'cameraTree', 'bamboo', 'elephant', 'ferns',
]

const PNG_SIG = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]

/** Minimal well-formedness check: balanced, properly nested tags with a single root. */
function wellFormed(xml: string): boolean {
  const body = xml.replace(/<\?[\s\S]*?\?>|<!--[\s\S]*?-->|<!\[CDATA\[[\s\S]*?\]\]>|<!DOCTYPE[^>]*>/gi, '')
  const stack: string[] = []
  let roots = 0
  const re = /<(\/?)([A-Za-z_][\w:.-]*)((?:"[^"]*"|'[^']*'|[^>"'])*?)(\/?)>/g
  let last = 0
  let m: RegExpExecArray | null
  while ((m = re.exec(body))) {
    if (body.slice(last, m.index).includes('<')) return false
    last = re.lastIndex
    const [, close, name, , self] = m
    if (close) {
      if (stack.pop() !== name) return false
    } else if (!self) {
      if (stack.length === 0) roots++
      stack.push(name)
    } else if (stack.length === 0) roots++
  }
  return stack.length === 0 && roots === 1 && !body.slice(last).includes('<')
}

function walk(dir: string): string[] {
  if (!existsSync(dir)) return []
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
    e.isDirectory() ? (e.name === 'node_modules' ? [] : walk(join(dir, e.name))) : [join(dir, e.name)],
  )
}

function localPath(url: string): string {
  // Vite serves source assets as "/src/assets/x.svg" in dev/test.
  return join(webRoot, url.replace(/^\//, ''))
}

const entries = Object.entries(manifest) as [string, string][]
const TEXT_EXT = new Set(['.ts', '.tsx', '.js', '.mjs', '.css', '.html', '.svg', '.json', '.md'])
const FORBIDDEN = /figma\.com|figma-alpha|api\/mcp\/asset/i

describe('asset manifest', () => {
  it('exports every required name', () => {
    for (const name of REQUIRED) expect(Object.keys(manifest), name).toContain(name)
  })

  it.each(entries)('%s resolves to a real, valid file under src/assets', (_name, url) => {
    expect(typeof url).toBe('string')
    expect(url).not.toMatch(/^(https?:|data:)/)
    const file = localPath(url)
    expect(file.startsWith(join(srcRoot, 'assets'))).toBe(true)
    expect(existsSync(file), file).toBe(true)
    expect(statSync(file).size).toBeGreaterThan(0)
    const buf = readFileSync(file)
    const ext = extname(file).toLowerCase()
    if (ext === '.svg') {
      const text = buf.toString('utf8')
      expect(text).toContain('<svg')
      expect(text.trim().endsWith('</svg>'), 'SVG must end with </svg>').toBe(true)
      expect(wellFormed(text), 'SVG tags must balance').toBe(true)
      expect(text.trimStart().toLowerCase().startsWith('<!doctype html')).toBe(false)
    } else if (ext === '.png') {
      expect([...buf.subarray(0, 8)]).toEqual(PNG_SIG)
      expect(buf.includes(Buffer.from('IEND')), 'PNG must contain IEND').toBe(true)
    } else {
      throw new Error(`unexpected asset type ${ext}`)
    }
  })
})

describe('asset files', () => {
  const files = walk(join(srcRoot, 'assets')).filter((f) => /\.(svg|png)$/i.test(f))

  it('has no unreferenced or empty files', () => {
    expect(files.length).toBeGreaterThan(0)
    const referenced = new Set(entries.map(([, u]) => localPath(u)))
    for (const f of files) {
      expect(statSync(f).size, f).toBeGreaterThan(0)
      expect(referenced.has(f), `unreferenced ${f}`).toBe(true)
    }
  })

  it('keeps root width and height on every SVG', () => {
    for (const f of files.filter((x) => x.endsWith('.svg'))) {
      const root = /<svg\b[^>]*>/i.exec(readFileSync(f, 'utf8'))?.[0] ?? ''
      expect(root, f).toMatch(/\swidth="[^"]+"/)
      expect(root, f).toMatch(/\sheight="[^"]+"/)
    }
  })
})

describe('no temporary Figma URLs', () => {
  it('appears in no text file under web/src or the built bundle', () => {
    const all = [...walk(srcRoot), ...walk(builtRoot)].filter(
      (f) => TEXT_EXT.has(extname(f).toLowerCase()) && !f.endsWith('assets.test.ts'),
    )
    for (const f of all) {
      expect(readFileSync(f, 'utf8'), f).not.toMatch(FORBIDDEN)
    }
  })
})
