import { useLayoutEffect, useRef, useState, type KeyboardEvent, type MouseEvent, type PointerEvent } from 'react'
import type { Box, Frame } from '../api/types'
import { t } from '../i18n'
import { Photo } from './Photo'

interface Size { w: number; h: number }

/** Corner marks as in the design: four right angles, `len` long. */
const corners = (x: number, y: number, w: number, h: number, len: number) => {
  const l = Math.min(len, w / 2, h / 2)
  return `M${x} ${y + l}V${y}H${x + l}M${x + w - l} ${y}H${x + w}V${y + l}`
    + `M${x + w} ${y + h - l}V${y + h}H${x + w - l}M${x + l} ${y + h}H${x}V${y + h - l}`
}

function BoxMark({ box, size, chosen, onChoose }:
  { box: Box; size: Size; chosen: boolean; onChoose?(id: number): void }) {
  const [x, y, w, h] = [box.bbox[0] * size.w, box.bbox[1] * size.h, box.bbox[2] * size.w, box.bbox[3] * size.h]
  const unit = Math.max(size.w / 610, size.h / 402) // one pixel of the design's 610 x 402 photo
  const score = box.conf.toFixed(2)
  const tagW = (box.category.length + score.length + 3) * 7.4 * unit + 20 * unit
  const tagX = Math.max(0, Math.min(x, size.w - tagW))
  const tagY = y >= 30 * unit ? y - 29 * unit : y + 4 * unit
  const choose = onChoose && ((e: MouseEvent | KeyboardEvent) => { e.stopPropagation(); onChoose(box.detection_id) })
  return (
    <g className={chosen ? 'photo-box photo-box--chosen' : 'photo-box'}
      {...(choose ? {
        role: 'button', tabIndex: 0, 'aria-pressed': chosen,
        'aria-label': t('review.box_label', { category: box.category, score }),
        onClick: choose,
        onPointerDown: (e: PointerEvent) => e.stopPropagation(),
        onKeyDown: (e: KeyboardEvent) => {
          if (e.key !== 'Enter' && e.key !== ' ') return
          e.preventDefault()
          choose(e)
        },
      } : { 'aria-hidden': true })}>
      <rect className="photo-box__area" x={x} y={y} width={w} height={h} />
      <path className="photo-box__corners" d={corners(x, y, w, h, 22 * unit)} />
      <rect className="photo-box__tag" x={tagX} y={tagY} width={tagW} height={26 * unit} rx={4 * unit} />
      <text className="photo-box__text" x={tagX + 10 * unit} y={tagY + 17.5 * unit} fontSize={13 * unit}>
        {box.category}<tspan dx={10 * unit}>{score}</tspan>
      </text>
    </g>
  )
}

/**
 * The large photo with its boxes. Zooming makes the photo larger inside a scrolling frame, so it can
 * be moved by dragging, by scrolling or with the keyboard. Give it `key={frame.id}`.
 */
export function PhotoViewer({ frame, showBoxes, zoomed, onZoom, chosenBox, onChooseBox }: {
  frame: Frame | undefined; showBoxes: boolean
  zoomed: boolean; onZoom(v: boolean): void
  chosenBox?: number; onChooseBox?(id: number): void
}) {
  const [size, setSize] = useState<Size | null>(null)
  const [missing, setMissing] = useState(false)
  const pane = useRef<HTMLDivElement>(null)
  const drag = useRef<{ x: number; y: number; moved: boolean } | null>(null)
  const aim = useRef({ x: 0.5, y: 0.5 })

  useLayoutEffect(() => {
    const el = pane.current
    if (!el || !zoomed) return
    el.scrollLeft = aim.current.x * el.scrollWidth - el.clientWidth / 2
    el.scrollTop = aim.current.y * el.scrollHeight - el.clientHeight / 2
    aim.current = { x: 0.5, y: 0.5 }
  }, [zoomed])

  if (!frame || missing) {
    return (
      <div className="photo-viewer photo-viewer--missing">
        <Photo frameId={null} className="" />
        <p className="t-small">{t('review.photo_none_hint')}</p>
      </div>
    )
  }
  const onMove = (e: PointerEvent) => {
    const d = drag.current
    const el = pane.current
    if (!d || !el || !zoomed) return
    const [dx, dy] = [e.clientX - d.x, e.clientY - d.y]
    if (!d.moved && Math.abs(dx) + Math.abs(dy) <= 3) return
    el.scrollLeft -= dx
    el.scrollTop -= dy
    drag.current = { x: e.clientX, y: e.clientY, moved: true }
  }
  const onClick = (e: MouseEvent) => {
    const moved = drag.current?.moved
    drag.current = null
    const r = pane.current?.getBoundingClientRect()
    if (moved || !r) return
    if (r.width > 0) aim.current = { x: (e.clientX - r.left) / r.width, y: (e.clientY - r.top) / r.height }
    onZoom(!zoomed)
  }
  return (
    <div className="photo-viewer">
      {/* Mouse users can click the photo; the button next to it does the same for everybody. */}
      <div ref={pane} className={zoomed ? 'photo-viewer__pane photo-viewer__pane--zoomed' : 'photo-viewer__pane'}
        tabIndex={zoomed ? 0 : undefined} role="group" aria-label={t('review.photo_strip')}
        onPointerDown={(e) => { drag.current = { x: e.clientX, y: e.clientY, moved: false } }}
        onPointerMove={onMove} onPointerLeave={() => { drag.current = null }} onClick={onClick}>
        <div className="photo-viewer__stage">
          <Photo frameId={frame.id} className="photo-viewer__img" onMissing={() => setMissing(true)}
            onShown={({ currentTarget: i }) => {
              if (i.naturalWidth > 0) setSize({ w: i.naturalWidth, h: i.naturalHeight })
            }} />
          {showBoxes && size && (
            <svg className="photo-viewer__boxes" viewBox={`0 0 ${size.w} ${size.h}`}>
              {frame.boxes.map((b) => (
                <BoxMark key={b.detection_id} box={b} size={size} chosen={b.detection_id === chosenBox}
                  onChoose={onChooseBox} />
              ))}
            </svg>
          )}
        </div>
      </div>
      <button type="button" className="photo-viewer__zoom" onClick={() => onZoom(!zoomed)}>
        {t(zoomed ? 'review.photo_zoom_out' : 'review.photo_zoom_in')}
      </button>
    </div>
  )
}
