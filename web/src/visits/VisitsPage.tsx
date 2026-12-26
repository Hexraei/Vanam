import { useState } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import type { VisitsBatch, VisitsBatchesOut, VisitsOut, VisitsShow } from '../api/types'
import { useSession } from '../auth/SessionProvider'
import { formatDay, formatNumber, toLocal } from '../home/format'
import { t, tCount } from '../i18n'
import { useHeadingFocus } from '../import/useHeadingFocus'
import backIcon from './back.svg'
import { useBatches, useVisits } from './data'
import { PreparePanel } from './PreparePanel'
import { Detections, Species } from './Results'
import { VisitItem } from './VisitItem'
import './visits.css'

type View = 'visits' | 'detections' | 'species'
const SHOW: Record<View, VisitsShow> = { visits: 'all', detections: 'detected', species: 'suggested' }
const viewOf = (v: string | null): View => (v === 'detections' || v === 'species' ? v : 'visits')
const linkTo = (batchId: number, view: View) =>
  ({ pathname: '/visits', search: `?import=${batchId}${view === 'visits' ? '' : `&view=${view}`}` })
/** Tells the next view that it was opened from here, so its heading takes the focus. */
const MOVED = { moved: true }

/** The batch is there, so are its visits: totals over all of them come with every page. */
function titleOf(view: View, out: VisitsOut | undefined): string {
  if (view === 'detections') return t('visits.detections_title')
  if (view === 'species') return t('visits.species_title')
  if (!out || out.summary.visits === 0) return t('nav.visits')
  const { visits, files } = out.summary
  return tCount('visits.title', visits, {
    n: formatNumber(visits), files: tCount('visits.files', files, { n: formatNumber(files) }),
  })
}

const modelOf = (name: string | null): string => (name === null ? '' : `${name} \u00b7`)

function subtitleOf(view: View, out: VisitsOut | undefined, open: boolean): string[] {
  if (!out || out.summary.visits === 0) return [t('visits.meaning')]
  if (view === 'detections') return [modelOf(out.models.detector), t('visits.detections_scores')]
  if (view === 'species') {
    const sums = out.rows.some((v) => v.suggestions.some((s) => s.rule === 'fuse_v1'))
    return [modelOf(out.models.classifier), t('visits.species_intro'), sums ? t('visits.species_sum') : '']
  }
  if (open) return [t('visits.close_hint')]
  return [t('visits.select_hint'), out.gap_seconds === null ? '' : t('visits.gap', { n: formatNumber(out.gap_seconds) })]
}

function ImportPicker({ batches, current, onPick }: {
  batches: VisitsBatch[]; current: number; onPick(id: number): void
}) {
  return (
    <label className="visits-picker">
      <span>{t('visits.import_label')}</span>
      <select value={current} onChange={(e) => onPick(Number(e.target.value))}>
        {batches.map((b) => (
          <option key={b.id} value={b.id}>
            {t('visits.import_option', {
              label: [b.label ?? t('visits.import_unnamed', { id: b.id }), b.camera].filter(Boolean).join(', '),
              when: formatDay(toLocal(b.started_at)) ?? '\u2013',
            })}
          </option>
        ))}
      </select>
    </label>
  )
}

function BatchVisits({ batch, info, view }: { batch: VisitsBatch; info: VisitsBatchesOut; view: View }) {
  const { user } = useSession()
  const moved = (useLocation().state as { moved?: boolean } | null)?.moved === true
  const heading = useHeadingFocus<HTMLHeadingElement>(moved)
  const [, setParams] = useSearchParams()
  const [openId, setOpenId] = useState<number | null>(null)
  const list = useVisits(batch.id, SHOW[view])
  const out = list.data?.pages[0]
  const rows = list.data?.pages.flatMap((p) => p.rows) ?? []
  const back = view === 'species' ? linkTo(batch.id, 'detections') : view === 'detections' ? linkTo(batch.id, 'visits') : '/import'
  const some = out !== undefined && out.summary.visits > 0

  return (
    <div className="visits">
      <div className="visits__top">
        <Link className="visits-back" to={back} state={MOVED}><img src={backIcon} alt="" aria-hidden="true" />{t('visits.back')}</Link>
        <ImportPicker batches={info.batches} current={batch.id}
          onPick={(id) => setParams(view === 'visits' ? { import: String(id) } : { import: String(id), view })} />
      </div>
      <header>
        <h1 className="t-page-title visits__title" tabIndex={-1} ref={heading}>{titleOf(view, out)}</h1>
        <p className="visits__sub">{subtitleOf(view, out, openId !== null).filter(Boolean).join(' ')}</p>
        {user.role === 'ranger' && <p className="t-small visits-quiet">{t('visits.ranger_note')}</p>}
      </header>

      <PreparePanel batch={batch} info={info} />

      {list.isPending && <p role="status">{t('visits.loading')}</p>}
      {list.isError && (
        <p role="alert" className="visits-note">
          {t('visits.error')}{' '}
          <button type="button" className="visits-link" onClick={() => void list.refetch()}>{t('visits.retry_load')}</button>
        </p>
      )}
      {out && !some && !batch.needs_prepare && batch.blocked === 'nothing_to_prepare' && (
        <p>{t(batch.files === 0 ? 'visits.no_files' : 'visits.none_listed')}</p>
      )}

      {some && view === 'visits' && (
        <ul className="visits-list" aria-label={t('nav.visits')}>
          {rows.map((v) => (
            <VisitItem key={v.event_id} visit={v} open={openId === v.event_id}
              onToggle={() => setOpenId(openId === v.event_id ? null : v.event_id)} />
          ))}
        </ul>
      )}
      {some && view === 'detections' && <Detections rows={rows} out={out} settings={info.settings} />}
      {some && view === 'species' && <Species rows={rows} out={out} />}

      {some && list.hasNextPage && (
        <div className="visits__more">
          <span className="visits-quiet" role="status">
            {t('visits.shown', { shown: formatNumber(rows.length), total: formatNumber(out.total) })}
          </span>
          <button type="button" className="visits-link" disabled={list.isFetchingNextPage}
            onClick={() => void list.fetchNextPage()}>{t('visits.more')}</button>
        </div>
      )}

      {some && (
        <div className="visits__actions">
          {view === 'visits' && <Link className="btn visits-cta" to={linkTo(batch.id, 'detections')} state={MOVED}>{t('visits.detections_title')}</Link>}
          {view === 'detections' && <Link className="btn visits-cta" to={linkTo(batch.id, 'species')} state={MOVED}>{t('visits.species_title')}</Link>}
          {view === 'species' && <Link className="btn visits-cta" to="/review">{t('visits.start_review')}</Link>}
        </div>
      )}
    </div>
  )
}

function Message({ children }: { children: React.ReactNode }) {
  return <div className="visits"><h1 className="t-page-title visits__title">{t('nav.visits')}</h1>{children}</div>
}

export function VisitsPage() {
  const [params] = useSearchParams()
  const { data, isError, refetch } = useBatches()
  const asked = params.get('import')
  const view = viewOf(params.get('view'))

  if (!data) {
    return (
      <Message>
        {isError ? (
          <p role="alert" className="visits-note">
            {t('visits.error')}{' '}
            <button type="button" className="visits-link" onClick={() => void refetch()}>{t('visits.retry_load')}</button>
          </p>
        ) : <p role="status">{t('visits.loading')}</p>}
      </Message>
    )
  }
  if (data.batches.length === 0) {
    return (
      <Message>
        <p>{t('visits.no_imports')}</p>
        <p><Link className="visits-link" to="/import">{t('visits.copy_link')}</Link></p>
      </Message>
    )
  }
  // Without a choice, the newest import is shown.
  const batch = asked === null ? data.batches[0] : data.batches.find((b) => String(b.id) === asked)
  if (!batch) {
    return (
      <Message>
        <p role="alert" className="visits-note">{t('visits.unknown_import')}</p>
        <p><Link className="visits-link" to="/visits">{t('nav.visits')}</Link></p>
      </Message>
    )
  }
  return <BatchVisits key={`${batch.id}:${view}`} batch={batch} info={data} view={view} />
}
