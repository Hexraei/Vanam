import { useId, useRef, type KeyboardEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import type { Priority, QueueRow, QueueSort, QueueState } from '../api/types'
import { useSessionRefresh } from '../auth/SessionProvider'
import { formatNumber } from '../home/format'
import { t, tCount } from '../i18n'
import {
  cameraName, eventPath, labelName, timeText, useGridSummary, useQueue, useQueueCameras, useQueueCounts, useSecondReviewWaiting,
} from './data'
import { useShortcuts } from './keys'
import { Photo } from './Photo'
import { LabelText } from './Suggestions'
import { useUndo } from './undo'

const PRIORITIES: Priority[] = ['protection', 'uncertain', 'normal', 'low']
const STATES: QueueState[] = ['pending', 'skipped', 'needs_label', 'decided', 'model_empty', 'second_review']
const isSort = (v: string | null): v is QueueSort => v === 'careful_first'
const isState = (v: string | null): v is QueueState => (STATES as (string | null)[]).includes(v)

function Row({ row, to }: { row: QueueRow; to: string }) {
  return (
    <li>
      <Link className="visit" to={to}>
        <span className="visit__camera"><bdi>{cameraName(row.camera)}</bdi></span>
        <span className="visit__photo"><Photo frameId={row.thumb_frame_id} thumb small lazy className="visit__img" /></span>
        <span className="visit__label">
          <span className="label">{row.top ? <LabelText label={row.top} /> : t('review.no_suggestion')}</span>
          {typeof row.photo_count === 'number' && (
            <span className="t-small review-muted visit__count">
              {tCount('review.photos', row.photo_count, { n: formatNumber(row.photo_count) })}
            </span>
          )}
          {(row.chips.length > 0 || row.confidence_band) && (
            <span className="chips">
              {row.confidence_band && <span className="chip">{t(`review.band_${row.confidence_band}`)}</span>}
              {row.chips.map((c) => <span key={c} className="chip">{t(`review.chip_${c}`)}</span>)}
            </span>
          )}
        </span>
        <span className="visit__time">{timeText(row.start_utc)}</span>
      </Link>
    </li>
  )
}

function Grids() {
  const { data } = useGridSummary()
  if (!data || (data.empty === 0 && data.species.length === 0)) return null
  return (
    <section className="grids" aria-labelledby="review-grids">
      <h2 className="review-section" id="review-grids">{t('review.grids_title')}</h2>
      <ul>
        {data.empty > 0 && (
          <li><Link className="grid-link" to="/review/grid?kind=empty">
            {t('review.grid_empty_link')} <span>{formatNumber(data.empty)}</span>
          </Link></li>
        )}
        {data.species.map((s) => (
          <li key={s.raw}><Link className="grid-link"
            to={`/review/grid?${new URLSearchParams({ kind: 'species', label: s.raw })}`}>
            {labelName(s.label)} <span>{formatNumber(s.count)}</span>
          </Link></li>
        ))}
      </ul>
    </section>
  )
}

/** What waits for a decision, the most urgent first, with the grids for simple cases. */
export function QueuePage() {
  const id = useId()
  const undo = useUndo()
  const [search, setSearch] = useSearchParams()
  const asked = search.get('state')
  const state = isState(asked) ? asked : 'pending'
  const camera = search.get('camera')
  const sort: QueueSort = isSort(search.get('sort')) ? 'careful_first' : 'default'
  const queue = useQueue(state, camera, sort)
  const cameras = useQueueCameras().data ?? []
  const secondWaiting = useSecondReviewWaiting()
  const counts = useQueueCounts(camera).data
  const tabList = useRef<HTMLDivElement>(null)
  useSessionRefresh(queue.dataUpdatedAt, state)
  useShortcuts((key) => (key === 'u' || key === 'ctrl+z') && undo.undoLast())

  // "Model says empty" is listed only when it holds something, or is the one being looked at.
  const states = STATES.filter((s) => s === 'second_review' ? secondWaiting || state === s
    : s !== 'model_empty' || (counts?.model_empty ?? 0) > 0 || state === s)
  // Pages are read one after another; an event that moved between two reads must not show twice.
  const rows = [...new Map(queue.data?.pages.flat().map((r) => [r.event_id, r])).values()]
  const groups = PRIORITIES.map((p) => ({ p, rows: rows.filter((r) => r.priority === p) })).filter((g) => g.rows.length > 0)
  const first = groups[0]?.rows[0]
  const pathOf = (r: QueueRow) => eventPath(r.event_id, state === 'second_review' ? state : 'review', camera)

  function show(next: { state?: QueueState; camera?: string | null; sort?: QueueSort }) {
    const s = next.state ?? state
    const c = next.camera === undefined ? camera : next.camera
    const o = next.sort ?? sort
    setSearch({ ...(s === 'pending' ? {} : { state: s }), ...(c ? { camera: c } : {}), ...(o === 'default' ? {} : { sort: o }) }, { replace: true })
  }
  function onTabKey(e: KeyboardEvent) {
    const by = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0
    if (by === 0) return
    e.preventDefault()
    const at = (states.indexOf(state) + by + states.length) % states.length
    show({ state: states[at] })
    tabList.current?.querySelectorAll<HTMLElement>('[role="tab"]')[at]?.focus()
  }

  return (
    <div className="review">
      <h1 className="review-title">{t('nav.ranger_review')}</h1>
      <p className="review-sub">{t('review.queue_intro')}</p>

      <div className="queue-bar">
        <div ref={tabList} role="tablist" className="tabs" aria-label={t('review.tabs_label')} onKeyDown={onTabKey}>
          {states.map((s) => (
            <button key={s} type="button" role="tab" id={`${id}-${s}`} aria-selected={s === state}
              aria-controls={`${id}-panel`} tabIndex={s === state ? 0 : -1} className="tab" onClick={() => show({ state: s })}>
              {t(`review.tab_${s}`)}
              {counts && <>{' '}<span className="tab__count">{formatNumber(counts[s])}</span></>}
            </button>
          ))}
        </div>
        <label className="queue-bar__camera">
          <span className="t-small">{t('review.camera_filter')}</span>
          <select className="review-input" value={camera ?? ''} onChange={(e) => show({ camera: e.target.value || null })}>
            <option value="">{t('review.all_cameras')}</option>
            {/* The filter in use stays listed after the last event of its camera is decided. */}
            {[...new Set([...cameras, ...(camera ? [camera] : [])])].map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </label>
        <label className="queue-bar__camera">
          <span className="t-small">{t('review.sort_label')}</span>
          <select className="review-input" value={sort} onChange={(e) => show({ sort: e.target.value as QueueSort })}>
            <option value="default">{t('review.sort_default')}</option>
            <option value="careful_first">{t('review.sort_careful_first')}</option>
          </select>
        </label>
        {first && <Link className="btn review-btn" to={pathOf(first)}>{t('review.start')}</Link>}
      </div>

      {counts && counts.restricted_waiting !== null && (
        <p className="t-small review-muted queue-restricted">
          {t('review.restricted_waiting', { n: formatNumber(counts.restricted_waiting) })}
        </p>
      )}

      {state === 'pending' && <Grids />}

      <div role="tabpanel" id={`${id}-panel`} aria-labelledby={`${id}-${state}`}>
        {queue.isPending && <p role="status" className="t-body">{t('review.loading')}</p>}
        {queue.isError && (
          <div role="alert" className="review-error">
            <p>{t('review.error')}</p>
            <button type="button" className="btn btn-secondary" onClick={() => void queue.refetch()}>{t('review.retry')}</button>
          </div>
        )}
        {queue.data && rows.length === 0 && <p className="review-empty">{t(`review.empty_${state}`)}</p>}
        {groups.map((g) => (
          <section key={g.p} aria-labelledby={`${id}-${g.p}`}>
            <h2 className={`queue-group queue-group--${g.p}`} id={`${id}-${g.p}`}>{t(`review.prio_${g.p}`)}</h2>
            <ul className="visits">{g.rows.map((r) => <Row key={r.event_id} row={r} to={pathOf(r)} />)}</ul>
          </section>
        ))}
        {queue.hasNextPage && (
          <button type="button" className="btn btn-secondary queue-more" disabled={queue.isFetching}
            onClick={() => void queue.fetchNextPage()}>
            {t('review.show_more')}
          </button>
        )}
      </div>
    </div>
  )
}
