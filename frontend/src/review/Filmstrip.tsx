import type { Frame } from '../api/types'

/** Thumbnails of the event's frames; ←/→ move between them. Hidden for a single frame. */
export function Filmstrip({ frames, current, onSelect }:
  { frames: Frame[], current: number, onSelect: (index: number) => void }) {
  if (frames.length < 2) return null
  return (
    <ol className="flex shrink-0 gap-2 overflow-x-auto py-1">
      {frames.map((f, i) => (
        <li key={f.id}>
          <button type="button" onClick={() => onSelect(i)} aria-label={`${i + 1} / ${frames.length}`}
                  aria-current={i === current ? 'true' : undefined}
                  className={`block size-14 overflow-hidden rounded-md border-2 bg-image-bg ${i === current ? 'border-accent' : 'border-transparent'}`}>
            <img src={`/api/frames/${f.id}/thumb`} alt="" loading="lazy" className="size-full object-cover"
                 onError={(e) => { e.currentTarget.style.visibility = 'hidden' }} />
          </button>
        </li>))}
    </ol>)
}
