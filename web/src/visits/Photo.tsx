import { useState } from 'react'
import type { Bbox } from '../api/types'
import { camera } from '../assets/manifest'
import { t } from '../i18n'

/** The four viewfinder corners of a box, in picture pixels. */
export function cornersPath([bx, by, bw, bh]: Bbox, width: number, height: number): string {
  const [x, y, w, h] = [bx * width, by * height, bw * width, bh * height]
  const c = Math.min(w, h, Math.max(w, h) / 4) / 3
  const [r, b] = [x + w, y + h]
  const f = (n: number) => Number(n.toFixed(2))
  return [[x, y + c, x, y, x + c, y], [r - c, y, r, y, r, y + c], [r, b - c, r, b, r - c, b], [x + c, b, x, b, x, b - c]]
    .map(([ax, ay, mx, my, zx, zy]) => `M${f(ax)} ${f(ay)}L${f(mx)} ${f(my)}L${f(zx)} ${f(zy)}`).join('')
}

const isBox = (b: Bbox | null): b is Bbox => Array.isArray(b) && b.length === 4

/**
 * One photo or a neutral tile. A photo that is not viewable is never requested, and the tile does
 * not say why. `fit`: "cover" fills the tile, "contain" shows the whole picture.
 */
export function Photo({ frameId, viewable, alt, boxes = [], full = false, fit = 'cover' }: {
  frameId: number; viewable: boolean; alt: string; boxes?: Array<Bbox | null>; full?: boolean
  fit?: 'cover' | 'contain'
}) {
  const [failed, setFailed] = useState(false)
  const [size, setSize] = useState<{ w: number; h: number } | null>(null)
  if (!viewable || failed) {
    const text = t(viewable ? 'visits.photo_failed' : 'visits.photo_hidden')
    return (
      <span className="visit-photo visit-photo--none" role="img" aria-label={text} title={text}>
        <img src={camera} alt="" aria-hidden="true" />
      </span>
    )
  }
  const drawn = boxes.filter(isBox)
  return (
    <span className={`visit-photo visit-photo--${fit}`}>
      <img src={`/api/frames/${frameId}${full ? '' : '/thumb'}`} alt={alt} loading="lazy" decoding="async"
        onError={() => setFailed(true)}
        onLoad={(e) => setSize({ w: e.currentTarget.naturalWidth, h: e.currentTarget.naturalHeight })} />
      {size !== null && size.w > 0 && drawn.length > 0 && (
        <svg aria-hidden="true" viewBox={`0 0 ${size.w} ${size.h}`}
          preserveAspectRatio={fit === 'cover' ? 'xMidYMid slice' : 'xMidYMid meet'}>
          {drawn.map((b, i) => {
            const d = cornersPath(b, size.w, size.h)
            return (
              <g key={i}>
                <path className="visit-box visit-box--edge" d={d} vectorEffect="non-scaling-stroke" />
                <path className="visit-box" d={d} vectorEffect="non-scaling-stroke" />
              </g>
            )
          })}
        </svg>
      )}
    </span>
  )
}
