import { useId } from 'react'
import type { VisitRow } from '../api/types'
import { formatDay } from '../home/format'
import { t } from '../i18n'
import { clockOf, filesOf, findingsOf, kindOf, useVisit, visitNumber } from './data'
import { Photo } from './Photo'

/** All photos of an open visit. Until they are here, the first few from the list are shown. */
function OpenPhotos({ visit }: { visit: VisitRow }) {
  const detail = useVisit(visit.event_id)
  const n = visitNumber(visit.number)
  const frames = detail.data?.frames ?? visit.frames.map((f) => ({ ...f, boxes: [] }))
  return (
    <span className="visit__open">
      {frames.map((f, i) => (
        <Photo key={f.frame_id} frameId={f.frame_id} viewable={f.viewable} boxes={f.boxes.map((b) => b.bbox)}
          alt={t('visits.photo_alt', { i: i + 1, n })} />
      ))}
      {frames.length === 0 && <span className="visit__quiet">{t('visits.no_frames')}</span>}
      {detail.isPending && <span className="sr-only">{t('visits.frames_loading')}</span>}
      {detail.isError && <span className="visit__quiet">{t('visits.frames_error')}</span>}
    </span>
  )
}

/** One visit. The whole row is the button that opens and closes it, as in the design. */
export function VisitItem({ visit, open, onToggle }: { visit: VisitRow; open: boolean; onToggle(): void }) {
  const id = useId()
  const n = visitNumber(visit.number)
  const clock = clockOf(visit.start_local)
  return (
    <li className={open ? 'visits-item visits-item--open' : 'visits-item'}>
      <button type="button" className="visit__row" aria-expanded={open}
        aria-labelledby={`${id}n ${id}t ${id}f`} aria-describedby={`${id}d`} onClick={onToggle}>
        <span id={`${id}n`} className="visit__number">{t('visits.number', { n })}</span>
        {open ? <OpenPhotos visit={visit} /> : (
          <span className="visit__stack">
            {visit.frames.map((f, i) => (
              <Photo key={f.frame_id} frameId={f.frame_id} viewable={f.viewable}
                alt={t('visits.photo_alt', { i: i + 1, n })} />
            ))}
            {visit.frames.length === 0 && <span className="visit__quiet">{t('visits.no_frames')}</span>}
          </span>
        )}
        <span id={`${id}d`} className="visit__about">
          <span className="visit__kind">{kindOf(visit)}</span>
          {findingsOf(visit).map((text) => <span key={text} className="visit__found">{text}</span>)}
        </span>
        <span id={`${id}t`} className="visit__time">
          {clock === null ? t('visits.time_unknown') : (
            <>
              <span>{clock}</span>
              <span className="visit__day">{formatDay(visit.start_local)}</span>
              {visit.time_estimated && <span className="visit__day">{t('visits.time_estimated')}</span>}
            </>
          )}
        </span>
        <span id={`${id}f`} className="visit__files">{filesOf(visit)}</span>
      </button>
    </li>
  )
}
