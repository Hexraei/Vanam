import { useRef, useState } from 'react'
import type { PointerEvent, WheelEvent } from 'react'
import type { Frame } from '../api/types'

const MAX_ZOOM = 5

/** Focus image on a neutral surround. Wheel or click zooms, drag pans when zoomed; boxes are
 * drawn from [xmin, ymin, width, height] fractions. Render with key={frame.id} so zoom
 * resets per frame. */
export function ImageViewer({ frame, showBoxes, onBoxClick, selectedBox }: {
  frame: Frame
  showBoxes: boolean
  onBoxClick?: (detectionId: number) => void
  selectedBox?: number
}) {
  const [zoom, setZoom] = useState(1)
  const [pan, setPan] = useState({ x: 0, y: 0 })
  const [ratio, setRatio] = useState(4 / 3)
  const drag = useRef<{ x: number, y: number, moved: boolean } | null>(null)

  const zoomTo = (next: number) => {
    const z = Math.min(MAX_ZOOM, Math.max(1, next))
    setZoom(z)
    if (z === 1) setPan({ x: 0, y: 0 })
  }
  const onWheel = (e: WheelEvent) => zoomTo(zoom * (e.deltaY < 0 ? 1.25 : 0.8))
  const onPointerDown = (e: PointerEvent) => {
    drag.current = { x: e.clientX, y: e.clientY, moved: false }
  }
  const onPointerMove = (e: PointerEvent) => {
    const d = drag.current
    if (!d || zoom === 1) return
    const dx = e.clientX - d.x
    const dy = e.clientY - d.y
    if (Math.abs(dx) + Math.abs(dy) > 3) d.moved = true
    drag.current = { x: e.clientX, y: e.clientY, moved: d.moved }
    setPan((p) => ({ x: p.x + dx / zoom, y: p.y + dy / zoom }))
  }
  const onPointerUp = () => {
    const d = drag.current
    drag.current = null
    if (d && !d.moved) zoomTo(zoom === 1 ? 2.5 : 1)
  }

  return (
    <div className="relative h-full w-full touch-none select-none overflow-hidden rounded-xl bg-image-bg"
         onWheel={onWheel} onPointerDown={onPointerDown} onPointerMove={onPointerMove}
         onPointerUp={onPointerUp} onPointerLeave={() => { drag.current = null }}>
      <div className="flex h-full w-full items-center justify-center [container-type:size]"
           style={{ transform: `scale(${zoom}) translate(${pan.x}px, ${pan.y}px)`,
                    cursor: zoom > 1 ? 'grab' : 'zoom-in' }}>
        {/* Fit the image box to the pane at the image's aspect ratio, so box fractions line up. */}
        <div className="relative" style={{ aspectRatio: ratio, width: `min(100cqw, ${ratio * 100}cqh)` }}>
          <img src={`/api/frames/${frame.id}`} alt="" draggable={false}
               onLoad={(e) => {
                 const { naturalWidth: w, naturalHeight: h } = e.currentTarget
                 if (w && h) setRatio(w / h)
               }}
               className="block size-full" />
          {showBoxes && frame.boxes.map((b) => {
            const [x, y, w, h] = b.bbox
            const selected = b.detection_id === selectedBox
            return (
              <button key={b.detection_id} type="button" aria-label={b.category} aria-pressed={selected}
                      onPointerDown={(e) => e.stopPropagation()}
                      onPointerUp={(e) => e.stopPropagation()}
                      onClick={() => onBoxClick?.(b.detection_id)}
                      className={`group absolute rounded-[3px] border-2 transition-colors duration-100 ${selected
                        ? 'border-accent bg-accent/15 shadow-[0_0_0_1px_rgba(255,255,255,0.9),0_0_0_3px_rgba(31,107,58,0.35)]'
                        : 'border-white shadow-[0_0_0_1px_rgba(0,0,0,0.55)] hover:bg-white/10'}`}
                      style={{ left: `${x * 100}%`, top: `${y * 100}%`,
                               width: `${w * 100}%`, height: `${h * 100}%` }}>
                <span aria-hidden
                      className={`absolute -top-px left-[-2px] -translate-y-full whitespace-nowrap rounded-t-[3px] px-1.5 text-[0.6875rem] font-semibold capitalize leading-[1.125rem] ${selected
                        ? 'bg-accent text-white' : 'bg-white text-ink'}`}>
                  {b.category}
                </span>
              </button>)
          })}
        </div>
      </div>
    </div>)
}
