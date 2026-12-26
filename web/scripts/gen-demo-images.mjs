// Writes the synthetic placeholder pictures of the hosted demo to public-demo/frames/1..N.svg.
// They are forest-coloured gradients with a "DEMO IMAGE" label: no real photographs.
import { mkdirSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const out = resolve(dirname(fileURLToPath(import.meta.url)), '..', 'public-demo', 'frames')
const COUNT = 30
const W = 640
const H = 400
// Must match subjectBox() in src/hostdemo/frames.ts.
const box = (n) => [0.14 + ((n * 7) % 5) * 0.08, 0.22 + ((n * 3) % 4) * 0.07, 0.34, 0.4]

mkdirSync(out, { recursive: true })
for (let n = 1; n <= COUNT; n++) {
  const hue = 95 + ((n * 11) % 50) // greens
  const [x, y, w, h] = box(n)
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}">
<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1">
<stop offset="0" stop-color="hsl(${hue + 20} 28% 34%)"/><stop offset="1" stop-color="hsl(${hue} 34% 16%)"/></linearGradient></defs>
<rect width="${W}" height="${H}" fill="url(#g)"/>
<path d="M0 ${H * 0.72} Q ${W * 0.3} ${H * 0.6} ${W * 0.55} ${H * 0.7} T ${W} ${H * 0.66} V ${H} H0 Z" fill="hsl(${hue} 30% 12%)" opacity="0.7"/>
<ellipse cx="${(x + w / 2) * W}" cy="${(y + h / 2) * H}" rx="${(w / 2) * W * 0.9}" ry="${(h / 2) * H * 0.8}" fill="hsl(${hue + 30} 18% 58%)" opacity="0.55"/>
<text x="${W / 2}" y="${H - 18}" text-anchor="middle" font-family="sans-serif" font-size="22" font-weight="700" letter-spacing="3" fill="#ffffff" opacity="0.85">DEMO IMAGE ${n}</text>
</svg>
`
  writeFileSync(join(out, `${n}.svg`), svg)
}
console.log(`wrote ${COUNT} images to ${out}`)
