import { useRef, useState, type KeyboardEvent } from 'react'
import { t, type CopyKey } from '../i18n'
import type { Band, CameraPoint } from './data'
import { formatStamp, isTrueTime } from './format'
import { fitCameras, isPlottable } from './mapFit'
import { Time } from './Time'

const W = 588
const H = 230
const PAD = 40
const BANDS: ReadonlyArray<readonly [Band, CopyKey]> = [
  ['day', 'home.legend_day'], ['week', 'home.legend_week'], ['older', 'home.legend_older'],
  ['unknown', 'home.legend_unknown'], ['none', 'home.legend_none'],
]
const bandLabel = (b: Band) => t(BANDS.find(([k]) => k === b)![1])
const nameOf = (c: CameraPoint) => c.name ?? c.code
const clip = (s: string, n: number) => (s.length > n ? `${s.slice(0, n - 1)}\u2026` : s)

function describe(c: CameraPoint): string {
  const when = formatStamp(c.last_photo_local)
  const parts = [`${nameOf(c)}: ${bandLabel(c.band)}`]
  if (when) {
    parts.push(isTrueTime(c.time_quality) ? when : `${when} (${t('home.time_fallback')})`)
  }
  return parts.join('. ')
}

/**
 * One glyph per band, shared by markers and legend so they always match. Shape carries the
 * band as well as colour: filled disc, ring with dot, thick hollow ring, dashed ring, thin ring.
 */
function BandGlyph({ band }: { band: Band }) {
  switch (band) {
    case 'day':
      return <g className="band-glyph band-glyph--day" data-shape="filled"><circle r="8" strokeWidth="2" /></g>
    case 'week':
      return (
        <g className="band-glyph band-glyph--week" data-shape="ring-dot">
          <circle r="7" strokeWidth="3" /><circle className="band-glyph__dot" r="2.5" strokeWidth="0" />
        </g>
      )
    case 'older':
      return <g className="band-glyph band-glyph--older" data-shape="thick-ring"><circle r="6" strokeWidth="4" /></g>
    case 'unknown':
      return <g className="band-glyph band-glyph--unknown" data-shape="dashed"><circle r="7" strokeWidth="2" strokeDasharray="3 2" /></g>
    default:
      return <g className="band-glyph band-glyph--none" data-shape="hollow"><circle r="7" strokeWidth="1.5" /></g>
  }
}

function Swatch({ band }: { band: Band }) {
  return (
    <svg className={`legend__swatch legend__swatch--${band}`} viewBox="-10 -10 20 20"
      width="16" height="16" aria-hidden="true"><BandGlyph band={band} /></svg>
  )
}

const GRID = 42
const steps = (size: number) => Array.from({ length: Math.ceil(size / GRID) - 1 }, (_, i) => (i + 1) * GRID)

/** A plain grid. Nothing here stands for terrain: Vanam has no map of the area. */
function Backdrop() {
  return (
    <g className="map__backdrop" aria-hidden="true">
      <rect className="map__ground" x="0" y="0" width={W} height={H} />
      {steps(W).map((x) => <line key={`x${x}`} className="map__grid" x1={x} x2={x} y1="0" y2={H} />)}
      {steps(H).map((y) => <line key={`y${y}`} className="map__grid" x1="0" x2={W} y1={y} y2={y} />)}
    </g>
  )
}

type Pt = { x: number; y: number }
const DIRS: Record<string, (dx: number, dy: number) => readonly [number, number]> = {
  ArrowRight: (dx, dy) => [dx, dy],
  ArrowLeft: (dx, dy) => [-dx, dy],
  ArrowDown: (dx, dy) => [dy, dx],
  ArrowUp: (dx, dy) => [-dy, dx],
}

/** The nearest marker in the arrow's direction; off-axis drift costs double. */
function neighbour(from: number, pts: Array<readonly [number, Pt]>, key: string): number | null {
  const here = pts.find(([id]) => id === from)?.[1]
  if (!here) return null
  // Markers on the very same spot cannot be told apart by direction: step through them in order.
  const i = pts.findIndex(([id]) => id === from)
  const step = key === 'ArrowRight' || key === 'ArrowDown' ? 1 : -1
  const twin = pts[i + step]
  if (twin && Math.abs(twin[1].x - here.x) < 0.001 && Math.abs(twin[1].y - here.y) < 0.001) return twin[0]
  let best: number | null = null
  let cost = Infinity
  for (const [id, p] of pts) {
    if (id === from) continue
    const [along, cross] = DIRS[key](p.x - here.x, p.y - here.y)
    if (along <= 0.001) continue
    const c = along + 2 * Math.abs(cross)
    if (c < cost) { cost = c; best = id }
  }
  return best
}

export function CameraMap({ cameras }: { cameras: CameraPoint[] }) {
  const [active, setActive] = useState<number | null>(null)
  const [roving, setRoving] = useState<number | null>(null)
  const svgRef = useRef<SVGSVGElement>(null)
  const plotted = cameras.filter(isPlottable)
  const unplotted = cameras.filter((c) => !isPlottable(c))
  const pos = fitCameras(plotted, W, H, PAD)
  // Reading order (top row first, then left to right): the order Home/End walk.
  const ordered = plotted.map((c) => [c.id, pos.get(c.id)!] as const)
    .sort((a, b) => a[1].y - b[1].y || a[1].x - b[1].x || a[0] - b[0])
  const stop = ordered.some(([id]) => id === roving) ? roving : (ordered[0]?.[0] ?? null)
  const go = (id: number) => {
    setRoving(id)
    svgRef.current?.querySelector<SVGElement>(`[data-cam="${id}"]`)?.focus()
  }
  const onKeyDown = (e: KeyboardEvent<SVGSVGElement>) => {
    if (e.altKey || e.ctrlKey || e.metaKey || stop === null) return
    let next: number | null | undefined
    if (e.key in DIRS) next = neighbour(stop, ordered.map(([id, p]) => [id, p] as const), e.key)
    else if (e.key === 'Home') next = ordered[0][0]
    else if (e.key === 'End') next = ordered[ordered.length - 1][0]
    else if (e.key === 'Enter' || e.key === ' ') { setActive(stop); e.preventDefault(); return }
    else if (e.key === 'Escape') { (document.activeElement as HTMLElement | null)?.blur(); return }
    else return
    e.preventDefault()
    if (next != null) go(next)
  }
  const on = plotted.find((c) => c.id === active)
  const at = on ? pos.get(on.id) : undefined
  return (
    <section className="card map" aria-labelledby="map-title">
      <div className="card__head">
        <h2 id="map-title" className="t-section">{t('home.camera_map_title')}</h2>
      </div>
      {cameras.length === 0 ? (
        <p className="empty">{t('home.empty_cameras')}</p>
      ) : (
        <>
          <svg className="map__svg" viewBox={`0 0 ${W} ${H}`} role="group"
            ref={svgRef} onKeyDown={onKeyDown} aria-label={t('home.camera_map_title')}>
            <Backdrop />
            {plotted.map((c, i) => {
              const p = pos.get(c.id)!
              return (
                <g key={c.id} className={`map__marker map__marker--${c.band}`}
                  transform={`translate(${p.x.toFixed(2)} ${p.y.toFixed(2)})`}
                  tabIndex={c.id === stop ? 0 : -1} data-cam={c.id} role="img" aria-label={describe(c)} data-order={Math.min(i, 9)}
                  onMouseEnter={() => setActive(c.id)} onMouseLeave={() => setActive(null)}
                  onFocus={() => { setActive(c.id); setRoving(c.id) }} onBlur={() => setActive(null)}>
                  <circle className="map__ring" r="14" />
                  <BandGlyph band={c.band} />
                </g>
              )
            })}
            {on && at && (() => {
              const bw = 180
              const bx = Math.min(Math.max(at.x - bw / 2, 4), W - bw - 4)
              const below = at.y < 62
              const by = below ? at.y + 18 : at.y - 58
              const when = formatStamp(on.last_photo_local)
              return (
                <g className="map__tip" aria-hidden="true">
                  <rect x={bx} y={by} width={bw} height="42" rx="8" />
                  <text x={bx + 10} y={by + 17}>{clip(nameOf(on), 26)}</text>
                  <text x={bx + 10} y={by + 33} className="map__tip-sub">
                    {when ?? t('home.time_unknown')}
                    {when && !isTrueTime(on.time_quality) ? ` \u00b7 ${t('home.time_fallback')}` : ''}
                  </text>
                </g>
              )
            })()}
          </svg>
          <p className="map__caption">{t('home.map_caption')}</p>
          {plotted.length === 0 && <p className="note">{t('home.map_no_plotted')}</p>}
          <ul className="legend">
            {BANDS.map(([band, key]) => (
              <li key={band} className="legend__item">
                <Swatch band={band} />
                <span>{t(key)}</span>
              </li>
            ))}
          </ul>
          {unplotted.length > 0 && (
            <div className="unplotted">
              <h3 className="unplotted__title">{t('home.cameras_without_location')}</h3>
              <ul className="unplotted__list">
                {unplotted.map((c) => (
                  <li key={c.id} className="unplotted__item">
                    <Swatch band={c.band} />
                    <span className="unplotted__name">{nameOf(c)}</span>
                    <span className="unplotted__band">{bandLabel(c.band)}</span>
                    {c.band !== 'none' && <Time value={c.last_photo_local} quality={c.time_quality} />}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}
    </section>
  )
}
