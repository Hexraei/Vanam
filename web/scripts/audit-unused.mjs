// Reports CSS classes, i18n keys and asset files in web/ that nothing references.
// Run from web/: node scripts/audit-unused.mjs. "dynamic" lines need a manual look at the template literal.
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, extname, basename } from 'node:path'

const walk = (d) =>
  readdirSync(d).flatMap((n) => {
    const p = join(d, n)
    return statSync(p).isDirectory() ? walk(p) : [p]
  })
const files = walk('src')
const code = files.filter((f) => /\.(ts|tsx)$/.test(f) && !f.endsWith('schema.d.ts'))
const codeText = code.map((f) => readFileSync(f, 'utf8')).join('\n')
const nonTest = code.filter((f) => !/\.test\.tsx?$/.test(f))
const nonTestText = nonTest.map((f) => readFileSync(f, 'utf8')).join('\n')
const e2eText = walk('e2e').map((f) => readFileSync(f, 'utf8')).join('\n')
const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

// ---- CSS classes
const classes = new Map()
for (const f of files.filter((f) => f.endsWith('.css'))) {
  const css = readFileSync(f, 'utf8').replace(/\/\*[\s\S]*?\*\//g, '').replace(/url\([^)]*\)/g, '')
  for (const m of css.matchAll(/([^{};]+)\{/g)) {
    if (m[1].trim().startsWith('@')) continue
    for (const c of m[1].matchAll(/\.([A-Za-z_][\w-]*)/g)) {
      if (!classes.has(c[1])) classes.set(c[1], new Set())
      classes.get(c[1]).add(f)
    }
  }
}
console.log('## CSS classes')
const unusedCls = []
for (const [c, fs] of [...classes].sort()) {
  const re = new RegExp(`(?<![\\w-])${esc(c)}(?![\\w-])`)
  if (re.test(nonTestText)) continue
  const dyn = [...nonTestText.matchAll(/([\w-]+)\$\{/g)].map((m) => m[1]).filter((p) => c.startsWith(p) && p.length > 2)
  const dynConcat = [...nonTestText.matchAll(/['"`]([\w-]+-)['"`]\s*\+/g)].map((m) => m[1]).filter((p) => c.startsWith(p))
  if (dyn.length || dynConcat.length) console.log(`dynamic  .${c}  (prefix ${[...dyn, ...dynConcat][0]})  ${[...fs]}`)
  else {
    unusedCls.push(c)
    console.log(`UNUSED   .${c}  ${[...fs]}`)
  }
}

// ---- i18n keys
const flat = (o, p = '') => Object.entries(o).flatMap(([k, v]) => (typeof v === 'object' && v ? flat(v, p + k + '.') : [p + k]))
console.log('\n## i18n keys (en.json)')
const keys = flat(JSON.parse(readFileSync('src/i18n/en.json', 'utf8')))
const prefixes = [...nonTestText.matchAll(/['"`]([\w.]+)\$\{/g)].map((m) => m[1]).filter((p) => p.includes('.'))
const concatPrefixes = [...nonTestText.matchAll(/['"`]([\w.]+\.)['"`]\s*\+/g)].map((m) => m[1])
for (const k of keys.sort()) {
  const base = k.replace(/_(one|other)$/, '')
  if ([base, k].some((b) => nonTestText.includes(`'${b}'`) || nonTestText.includes(`"${b}"`) || nonTestText.includes('`' + b + '`'))) continue
  const p = [...prefixes, ...concatPrefixes].find((x) => base.startsWith(x))
  if (p) console.log(`dynamic  ${k}  (prefix ${p})`)
  else console.log(`UNUSED   ${k}${new RegExp(esc(base)).test(codeText + e2eText) ? '  (only in tests/e2e)' : ''}`)
}

// ---- assets
console.log('\n## assets')
const cssAll = files.filter((f) => f.endsWith('.css')).map((f) => readFileSync(f, 'utf8')).join('\n')
const refText = nonTestText + cssAll + readFileSync('index.html', 'utf8')
for (const f of files.filter((f) => /\.(svg|png|jpe?g|webp|woff2?)$/.test(f))) {
  const b = basename(f)
  if (!refText.includes(b)) console.log(`UNUSED   ${f}`)
}

// ---- CSS custom properties
console.log('\n## CSS custom properties')
const defs = new Set([...cssAll.matchAll(/(?<![\w-])(--[\w-]+)\s*:/g)].map((m) => m[1]))
const srcAll = cssAll + nonTestText
for (const d of [...defs].sort()) {
  if (!new RegExp(`var\\(\\s*${esc(d)}\\b`).test(srcAll) && !new RegExp(`['"\`]${esc(d)}['"\`]`).test(nonTestText)) console.log(`UNUSED   ${d}`)
}
