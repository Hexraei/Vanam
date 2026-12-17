import { ImageOff } from 'lucide-react'
import type { Frame } from '../api/types'

/** Thumbnails of the event's frames; ←/→ move between them. Hidden for a single frame. */
export function Filmstrip({ frames, current, onSelect }:
  { frames: Frame[], current: number, onSelect: (index: number) => void }) {
  if (frames.length < 2) return null
  return (
    <ol className="scroll-quiet flex shrink-0 gap-2 overflow-x-auto px-0.5 py-1">
      {frames.map((f, i) => (
        <li key={f.id} className="shrink-0">
          <button type="button" onClick={() => onSelect(i)} aria-label={`${i + 1} / ${frames.length}`}
                  aria-current={i === current ? 'true' : undefined}
                  className={`relative grid aspect-[4/3] w-20 place-items-center overflow-hidden rounded-lg bg-image-bg transition-[box-shadow,opacity] duration-100 ${
                    i === current ? 'ring-[3px] ring-accent ring-offset-2 ring-offset-bg' : 'opacity-75 ring-1 ring-line hover:opacity-100'}`}>
            <ImageOff aria-hidden className="size-4 text-muted/50" />
            <img src={`/api/frames/${f.id}/thumb`} alt="" loading="lazy" className="absolute inset-0 size-full object-cover"
                 onError={(e) => { e.currentTarget.style.visibility = 'hidden' }} />
            <span aria-hidden className="absolute bottom-1 left-1 rounded bg-ink/70 px-1 text-[0.6875rem] font-medium leading-4 text-white">
              {i + 1}
            </span>
          </button>
        </li>))}
    </ol>)
}
