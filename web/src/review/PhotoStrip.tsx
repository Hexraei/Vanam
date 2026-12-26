import { useEffect, useRef } from 'react'
import type { Frame } from '../api/types'
import { photoJoin } from '../assets/manifest'
import { formatNumber } from '../home/format'
import { t } from '../i18n'
import { Photo } from './Photo'

export function PhotoStrip({ frames, current, onSelect }:
  { frames: Frame[]; current: number; onSelect(index: number): void }) {
  const active = useRef<HTMLLIElement>(null)
  useEffect(() => { active.current?.scrollIntoView?.({ block: 'nearest', inline: 'nearest' }) }, [current])
  if (frames.length < 2) return null
  return (
    <div className="photo-strip">
      <ol className="photo-strip__list" aria-label={t('review.photo_strip')}>
        {frames.map((f, i) => (
          <li key={f.id} ref={i === current ? active : undefined}>
            <button type="button" className="photo-strip__item" aria-current={i === current ? 'true' : undefined}
              aria-label={t('review.photo_of', { n: formatNumber(i + 1), total: formatNumber(frames.length) })}
              onClick={() => onSelect(i)}>
              <img className="photo-strip__join" src={photoJoin} alt="" aria-hidden="true" />
              <Photo frameId={f.id} thumb small className="photo-strip__img" />
              <span className="photo-strip__focus" aria-hidden="true" />
            </button>
          </li>
        ))}
      </ol>
      <span className="t-small photo-strip__count" aria-hidden="true">
        {formatNumber(current + 1)} / {formatNumber(frames.length)}
      </span>
    </div>
  )
}
