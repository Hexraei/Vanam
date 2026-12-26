import type { CameraPoint } from './data'

export interface Pos { x: number; y: number }
export type Plottable = CameraPoint & { lat: number; lon: number }

/** Only cameras with real, in-range coordinates are plotted; nothing ever lands at 0,0. */
export function isPlottable(c: CameraPoint): c is Plottable {
  return typeof c.lat === 'number' && typeof c.lon === 'number'
    && Number.isFinite(c.lat) && Number.isFinite(c.lon)
    && Math.abs(c.lat) <= 90 && Math.abs(c.lon) <= 180
}

const EPS = 1e-9

/**
 * Equirectangular fit of the cameras' bounding box into a w x h box with padding.
 * Longitude is scaled by cos(mean latitude). Zero, one and coincident cameras are centred.
 */
export function fitCameras(cams: Plottable[], w: number, h: number, pad: number): Map<number, Pos> {
  const out = new Map<number, Pos>()
  if (cams.length === 0) return out
  const meanLat = cams.reduce((s, c) => s + c.lat, 0) / cams.length
  const k = Math.max(Math.cos((meanLat * Math.PI) / 180), 0.01)
  const pts = cams.map((c) => ({ id: c.id, x: c.lon * k, y: -c.lat }))
  const xs = pts.map((p) => p.x)
  const ys = pts.map((p) => p.y)
  const [x0, x1] = [Math.min(...xs), Math.max(...xs)]
  const [y0, y1] = [Math.min(...ys), Math.max(...ys)]
  const spanX = x1 - x0
  const spanY = y1 - y0
  const fits: number[] = []
  if (spanX > EPS) fits.push((w - 2 * pad) / spanX)
  if (spanY > EPS) fits.push((h - 2 * pad) / spanY)
  const scale = fits.length ? Math.min(...fits) : 0
  const cx = (x0 + x1) / 2
  const cy = (y0 + y1) / 2
  for (const p of pts) {
    out.set(p.id, { x: w / 2 + (p.x - cx) * scale, y: h / 2 + (p.y - cy) * scale })
  }
  return out
}
