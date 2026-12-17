import { ImageOff } from 'lucide-react'
import type { Frame } from '../api/types'

/** Thumbnails of the event's frames on the dark stage; ←/→ move between them. Hidden for a
 * single frame. */
export function Filmstrip({ frames, current, onSelect }:
  { frames: Frame[], current: number, onSelect: (index: number) => void }) {
  if (frames.length < 2) return null
  return (
    <ol className="scroll-quiet flex min-w-0 shrink gap-1.5 overflow-x-auto py-1">
      {frames.map((f, i) => (
        <li key={f.id} className="shrink-0">
          <button type="button" onClick={() => onSelect(i)} aria-label={`${i + 1} / ${frames.length}`}
                  aria-current={i === current ? 'true' : undefined}
                  className={`relative grid aspect-[4/3] w-16 place-items-center overflow-hidden rounded-md bg-image-bg transition-[box-shadow,opacity] duration-100 sm:w-20 ${
                    i === current ? 'ring-2 ring-sun' : 'opacity-55 hover:opacity-100'}`}>
            <ImageOff aria-hidden className="size-4 text-stage-muted/50" />
            <img src={`/api/frames/${f.id}/thumb`} alt="" loading="lazy" className="absolute inset-0 size-full object-cover"
                 onError={(e) => { e.currentTarget.style.visibility = 'hidden' }} />
            <span aria-hidden className="absolute bottom-0.5 left-0.5 rounded-sm bg-stage/80 px-1 font-mono text-[0.625rem] font-medium leading-4 text-white">
              {i + 1}
            </span>
          </button>
        </li>))}
    </ol>)
}
