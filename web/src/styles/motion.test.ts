import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'

function cssFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n)
    return statSync(p).isDirectory() ? cssFiles(p) : p.endsWith('.css') ? [p] : []
  })
}
const root = join(__dirname, '..')
const files = cssFiles(root).map((p) => ({
  p, css: readFileSync(p, 'utf8').replace(/\/\*[\s\S]*?\*\//g, ''),
}))
const SAFE = new Set(['transform', 'opacity', 'color', 'background-color', 'border-color',
  'box-shadow', 'outline-color', 'filter'])

/** Brace-matched body of the first at-rule whose prelude matches `re`, plus its span. */
function atRule(css: string, re: RegExp): { body: string; start: number; end: number } | null {
  const m = re.exec(css)
  if (!m) return null
  const open = css.indexOf('{', m.index)
  let depth = 0
  for (let i = open; i < css.length; i++) {
    if (css[i] === '{') depth++
    else if (css[i] === '}' && --depth === 0) {
      return { body: css.slice(open + 1, i), start: m.index, end: i + 1 }
    }
  }
  return null
}
const REDUCED = /@media\s*\(\s*prefers-reduced-motion\s*:\s*reduce\s*\)/

const tokensCss = files.find((f) => f.p.endsWith('tokens.css'))!.css
const tokens = new Map([...tokensCss.matchAll(/(--(?:motion|ease)-[\w-]+)\s*:\s*([^;]+);/g)]
  .map((m) => [m[1], m[2].trim()]))

/** Component CSS with the reduced-motion block removed. */
function outsideReduced(css: string): string {
  const r = atRule(css, REDUCED)
  return r ? css.slice(0, r.start) + css.slice(r.end) : css
}
const componentFiles = files.filter((f) => !f.p.endsWith('tokens.css'))
const MOTION_DECL = /(?<![\w-])(?:animation(?:-duration|-timing-function)?|transition(?:-duration|-timing-function)?)\s*:([^;}]+)/g

function ms(v: string): number {
  return v.endsWith('ms') ? parseFloat(v) : parseFloat(v) * 1000
}

describe('motion rules', () => {
  it('has a prefers-reduced-motion block that zeroes durations', () => {
    const all = files.map((f) => f.css).join('\n')
    const r = atRule(all, REDUCED)
    expect(r).not.toBeNull()
    expect(r!.body).toMatch(/animation-duration:\s*0\.01ms/)
    expect(r!.body).toMatch(/transition-duration:\s*0\.01ms/)
  })

  it('tokens define durations <= 400ms and an easing', () => {
    for (const k of ['--motion-fast', '--motion-base', '--motion-slow']) {
      expect(tokens.has(k), k).toBe(true)
      expect(ms(tokens.get(k)!), k).toBeLessThanOrEqual(400)
    }
    expect(tokens.get('--ease-out')).toMatch(/^cubic-bezier\(/)
  })

  it('component CSS uses only motion tokens: no literal duration or easing', () => {
    for (const { p, css } of componentFiles) {
      for (const m of outsideReduced(css).matchAll(MOTION_DECL)) {
        const value = m[1].replace(/var\(--(?:motion|ease)-[\w-]+\)/g, '')
        expect(value, `${p}: ${m[0]}`).not.toMatch(/\d+(?:\.\d+)?m?s\b|cubic-bezier|\bease|\blinear\b|steps\(/)
      }
    }
  })

  it('resolved durations never exceed 400ms', () => {
    for (const { p, css } of componentFiles) {
      for (const m of outsideReduced(css).matchAll(MOTION_DECL)) {
        const resolved = m[1].replace(/var\((--[\w-]+)\)/g, (_x, k: string) => tokens.get(k) ?? '')
        for (const d of resolved.matchAll(/(?<![\w.-])(\d*\.?\d+)(ms|s)\b/g)) {
          expect(ms(d[0]), `${p}: ${m[0]}`).toBeLessThanOrEqual(400)
        }
      }
    }
  })

  it('only transform, opacity, colours and shadows are animated', () => {
    for (const { p, css } of files) {
      for (const m of css.matchAll(/transition-property\s*:([^;}]+)/g)) {
        for (const prop of m[1].split(',').map((s) => s.trim())) {
          expect(SAFE.has(prop), `${p}: transition-property ${prop}`).toBe(true)
        }
      }
      for (const m of css.matchAll(/(?<![\w-])transition\s*:([^;}]+)/g)) {
        for (const part of m[1].replace(/\([^)]*\)/g, '').split(',')) {
          const prop = part.trim().split(/\s+/)[0]
          if (prop === 'none') continue
          expect(SAFE.has(prop), `${p}: transition ${prop}`).toBe(true)
        }
      }
      let rest = css
      for (;;) {
        const k = atRule(rest, /@keyframes[^{]+/)
        if (!k) break
        for (const decl of k.body.matchAll(/([\w-]+)\s*:/g)) {
          expect(SAFE.has(decl[1]), `${p}: keyframes animates ${decl[1]}`).toBe(true)
        }
        rest = rest.slice(k.end)
      }
    }
  })
})
