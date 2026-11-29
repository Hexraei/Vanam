import { LayoutGrid, ShieldAlert } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { useQueue, useQueueCameras, useTriageSummary } from '../api/queries'
import type { Priority, QueueRow, QueueState } from '../api/types'
import { LabelName } from '../review/LabelName'
import { useT } from '../i18n/useT'
import { Chip } from '../ui/Chip'

const GROUPS: Priority[] = ['protection', 'uncertain', 'normal', 'low']
const GROUP_KEY: Record<Priority, string> = {
  protection: 'prio_protection', uncertain: 'prio_uncertain', normal: 'prio_normal', low: 'prio_low',
}
const tabClass = (active: boolean) => 'min-h-11 rounded-lg px-4 font-medium '
  + (active ? 'bg-accent-soft text-accent' : 'text-muted hover:text-ink')
const PAGE = 200
const gridLinkClass = 'flex min-h-11 items-center gap-2 rounded-lg border border-line bg-surface px-3 hover:bg-accent-soft'
const startClass = 'inline-flex min-h-11 items-center justify-center rounded-lg bg-accent px-4 font-medium text-white hover:brightness-110'

function formatTime(iso: string | null, unknownLabel: string): string {
  if (!iso) return unknownLabel
  const d = new Date(iso)
  const day = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short' }).format(d)
  const time = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(d)
  return `${day}, ${time}`
}

function QueueItem({ row, href }: { row: QueueRow, href: string }) {
  const t = useT()
  return (
    <li>
      <Link to={href} className="flex min-h-11 items-center gap-3 rounded-lg border border-line bg-surface p-2 hover:bg-accent-soft">
        {row.thumb_frame_id !== null
          ? <img src={`/api/frames/${row.thumb_frame_id}/thumb`} alt="" loading="lazy"
                 className="size-16 shrink-0 rounded-md bg-image-bg object-cover" />
          : <div aria-hidden className="size-16 shrink-0 rounded-md bg-image-bg" />}
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <div className="flex flex-wrap items-center gap-x-3 text-sm text-muted">
            <span>{row.camera ?? t('no_camera')}</span>
            <span>{formatTime(row.start_utc, t('time_unknown_chip'))}</span>
          </div>
          {row.top ? <LabelName label={row.top} /> : <span className="text-muted">{t('no_suggestion')}</span>}
          {row.chips.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {row.chips.map((chip) => <Chip key={chip}>{t(chip)}</Chip>)}
            </div>)}
        </div>
      </Link>
    </li>)
}

/** Review queue: state tabs, camera filter, and rows grouped by priority. */
export function Queue() {
  const t = useT()
  const [tab, setTab] = useState<QueueState>('pending')
  const [camera, setCamera] = useState('')
  const [limit, setLimit] = useState(PAGE)
  const secondReview = useQueue('second_review')
  const paged = tab !== 'second_review'
  const current = useQueue(tab, camera || undefined, paged ? limit : undefined)
  const cameras = useQueueCameras().data ?? []
  const triage = useTriageSummary().data
  const hasGrid = tab === 'pending' && !!triage && (triage.empty > 0 || triage.species.length > 0)
  const rows = current.data ?? []
  const suffix = tab === 'second_review' ? '?mode=second_review' : ''
  const href = (id: number) => {
    const params = new URLSearchParams(suffix.slice(1))
    if (camera) params.set('camera', camera)
    const q = params.toString()
    return `/review/${id}${q ? `?${q}` : ''}`
  }
  const groups = GROUPS
    .map((priority) => ({ priority, items: rows.filter((r) => r.priority === priority) }))
    .filter((g) => g.items.length > 0)
  const tabs: { state: QueueState, label: string }[] = [
    { state: 'pending', label: t('pending_tab') },
    { state: 'skipped', label: t('skipped_tab') },
    ...((secondReview.data?.length ?? 0) > 0 ? [{ state: 'second_review' as const, label: t('second_review_chip') }] : []),
  ]

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-4 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <div role="tablist" className="flex flex-wrap gap-1">
          {tabs.map(({ state, label }) => (
            <button key={state} type="button" role="tab" aria-selected={tab === state}
                    className={tabClass(tab === state)} onClick={() => { setTab(state); setLimit(PAGE) }}>
              {label}
            </button>))}
        </div>
        <select aria-label={t('camera')} value={camera} onChange={(e) => { setCamera(e.target.value); setLimit(PAGE) }}
                className="ml-auto min-h-11 rounded-lg border border-line bg-surface px-3">
          <option value="">{t('all_cameras')}</option>
          {cameras.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
      </div>

      {hasGrid && (
        <section aria-labelledby="grid-heading" className="flex flex-col gap-2">
          <h2 id="grid-heading" className="flex items-center gap-2 text-sm font-semibold text-muted">
            <LayoutGrid aria-hidden className="size-4" />{t('triage_grid')}
          </h2>
          <ul className="flex flex-wrap gap-2">
            {triage.empty > 0 && (
              <li><Link to="/triage?kind=empty" className={gridLinkClass}>
                {t('triage_empty')} <span className="tabular-nums text-muted">{triage.empty}</span>
              </Link></li>)}
            {triage.species.map((g) => (
              <li key={g.raw}><Link to={`/triage?${new URLSearchParams({ kind: 'species', label: g.raw })}`} className={gridLinkClass}>
                <LabelName label={g.label} /> <span className="tabular-nums text-muted">{g.count}</span>
              </Link></li>))}
          </ul>
        </section>)}

      {current.isPending ? null : rows.length === 0 ? (
        <p className="py-8 text-center text-lg">{t('all_done')}</p>
      ) : (
        <>
          <div className="flex justify-end">
            <Link to={href(groups[0].items[0].event_id)} className={startClass}>{t('start')}</Link>
          </div>
          {groups.map(({ priority, items }) => (
            <section key={priority} className="flex flex-col gap-2">
              <h2>
                {priority === 'protection'
                  ? <Chip tone="protect" icon={<ShieldAlert aria-hidden className="size-4" />}>{t(GROUP_KEY[priority])}</Chip>
                  : <span className="text-sm font-semibold text-muted">{t(GROUP_KEY[priority])}</span>}
              </h2>
              <ul className="flex flex-col gap-2">
                {items.map((r) => <QueueItem key={r.event_id} row={r} href={href(r.event_id)} />)}
              </ul>
            </section>))}
          {paged && rows.length >= limit && (
            <button type="button" onClick={() => setLimit((l) => l + PAGE)} disabled={current.isFetching}
                    className="min-h-11 self-center rounded-lg border border-line bg-surface px-4 font-medium hover:bg-accent-soft">
              {t('show_more')}
            </button>)}
        </>)}
    </div>)
}
