import { ArrowRight, CheckCircle2, CircleSlash, ImageOff, PawPrint, ShieldAlert } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { Link } from 'react-router'
import { useQueue, useQueueCameras, useTriageSummary } from '../api/queries'
import type { Priority, QueueRow, QueueState } from '../api/types'
import { LabelName } from '../review/LabelName'
import { useT } from '../i18n/useT'
import { buttonClass } from '../ui/buttonClass'
import { Card, EmptyState, PageHeader, SkeletonGrid } from '../ui/Card'
import { Chip } from '../ui/Chip'

const GROUPS: Priority[] = ['protection', 'uncertain', 'normal', 'low']
const GROUP_KEY: Record<Priority, string> = {
  protection: 'prio_protection', uncertain: 'prio_uncertain', normal: 'prio_normal', low: 'prio_low',
}
/** Each priority has its own heading; the card frame repeats it so order shows at a glance. */
const FRAME: Record<Priority, string> = {
  protection: 'ring-2 ring-protect', uncertain: 'ring-1 ring-attn/45', normal: 'ring-1 ring-line', low: 'ring-1 ring-line',
}
const ATTN_CHIPS = new Set(['no_images_yet', 'partly_analysed', 'clock_fallback', 'time_unknown_chip'])
const PAGE = 200

function formatTime(iso: string | null, unknownLabel: string): string {
  if (!iso) return unknownLabel
  const d = new Date(iso)
  const day = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short' }).format(d)
  const time = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(d)
  return `${day} ${time}`
}

/** One event as a contact-sheet print: the photo, then what it might be, where and when. */
function EventCard({ row, href }: { row: QueueRow, href: string }) {
  const t = useT()
  return (
    <li>
      <Link to={href}
        className={`group flex h-full flex-col overflow-hidden rounded-2xl bg-surface transition-[box-shadow,transform] duration-100 hover:-translate-y-0.5 hover:shadow-[0_14px_30px_-14px_rgb(28_27_23/0.35)] ${FRAME[row.priority]}`}>
        <div className="relative aspect-[4/3] bg-image-bg">
          {row.thumb_frame_id !== null
            ? <img src={`/api/frames/${row.thumb_frame_id}/thumb`} alt="" loading="lazy" className="size-full object-cover" />
            : <div aria-hidden className="grid size-full place-items-center text-stage-muted/60"><ImageOff className="size-6" /></div>}
          {row.priority === 'protection' && (
            <span aria-hidden className="absolute left-2 top-2 grid size-7 place-items-center rounded-full bg-protect text-white">
              <ShieldAlert className="size-4" />
            </span>)}
        </div>
        <div className="flex flex-1 flex-col gap-2 p-3">
          <div className="font-semibold leading-snug text-ink">
            {row.top ? <LabelName label={row.top} /> : <span className="font-normal text-muted">{t('no_suggestion')}</span>}
          </div>
          <div className="mt-auto flex flex-wrap items-center gap-x-2 gap-y-0.5 font-mono text-xs text-muted">
            <span className="font-medium text-ink-soft">{row.camera ?? t('no_camera')}</span>
            <span aria-hidden>/</span>
            <span>{formatTime(row.start_utc, t('time_unknown_chip'))}</span>
          </div>
          {row.chips.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {row.chips.map((chip) => (
                <Chip key={chip} tone={chip === 'second_review_chip' ? 'accent' : ATTN_CHIPS.has(chip) ? 'attn' : 'neutral'}>
                  {t(chip)}
                </Chip>))}
            </div>)}
        </div>
      </Link>
    </li>)
}

/** A shortcut to a grid of look-alike events, with the count set large. */
function BatchTile({ to, icon, children, count }:
  { to: string, icon: ReactNode, children: ReactNode, count: number }) {
  return (
    <li className="shrink-0 basis-[13rem] snap-start sm:basis-auto">
      <Link to={to}
        className="group flex h-full flex-col gap-4 rounded-2xl bg-stage p-4 text-white transition-colors duration-100 hover:bg-stage-2">
        {/* Name first for screen readers ("No animal found, 12"); the count shows on top. */}
        <span className="order-2 flex items-end justify-between gap-2 text-sm font-semibold">
          <span className="min-w-0">{children}</span>
          <ArrowRight aria-hidden className="size-4 shrink-0 text-white/60 transition-transform duration-100 group-hover:translate-x-0.5" />
        </span>
        <span className="order-1 flex items-start justify-between gap-3">
          <span className="font-display text-4xl font-semibold leading-none text-sun">{count}</span>
          <span aria-hidden className="grid size-9 place-items-center rounded-full bg-white/10 text-white/80">{icon}</span>
        </span>
      </Link>
    </li>)
}

/** Review queue: title and Start, batch shortcuts, then the events as a contact sheet grouped
 * by priority, with state tabs and a camera filter. */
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
    <div className="mx-auto flex w-full max-w-7xl flex-col gap-8 px-4 py-8 sm:px-8 sm:py-10">
      <PageHeader title={t('review_queue')}
        actions={!current.isPending && rows.length > 0 && (
          <Link to={href(groups[0].items[0].event_id)} className={buttonClass('primary', 'lg')}>
            {t('start')}<ArrowRight aria-hidden className="size-5" />
          </Link>)} />

      {hasGrid && (
        <section aria-labelledby="grid-heading" className="flex flex-col gap-3">
          <h2 id="grid-heading" className="font-mono text-xs font-medium uppercase tracking-[0.14em] text-muted">{t('triage_grid')}</h2>
          <ul className="scroll-quiet -mx-4 flex snap-x gap-3 overflow-x-auto px-4 pb-1 sm:mx-0 sm:grid sm:grid-cols-3 sm:overflow-visible sm:px-0 lg:grid-cols-4">
            {triage.empty > 0 && (
              <BatchTile to="/triage?kind=empty" count={triage.empty} icon={<CircleSlash className="size-4" />}>
                {t('triage_empty')}
              </BatchTile>)}
            {triage.species.map((g) => (
              <BatchTile key={g.raw} to={`/triage?${new URLSearchParams({ kind: 'species', label: g.raw })}`}
                         count={g.count} icon={<PawPrint className="size-4" />}>
                <LabelName label={g.label} />
              </BatchTile>))}
          </ul>
        </section>)}

      <div className="flex flex-wrap items-end gap-x-6 gap-y-3 border-b border-line-strong">
        <div role="tablist" className="-mb-px flex gap-6">
          {tabs.map(({ state, label }) => (
            <button key={state} type="button" role="tab" aria-selected={tab === state}
                    className={`min-h-11 border-b-2 pb-1 text-[0.9375rem] font-semibold transition-colors duration-100 ${
                      tab === state ? 'border-ink text-ink' : 'border-transparent text-muted hover:text-ink'}`}
                    onClick={() => { setTab(state); setLimit(PAGE) }}>
              {label}
            </button>))}
        </div>
        <select aria-label={t('camera')} value={camera} onChange={(e) => { setCamera(e.target.value); setLimit(PAGE) }}
                className="mb-2 ml-auto min-h-11 rounded-full border border-line-strong bg-surface px-4 font-mono text-sm text-ink hover:border-ink/40">
          <option value="">{t('all_cameras')}</option>
          {cameras.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
      </div>

      {current.isPending ? <SkeletonGrid n={8} /> : rows.length === 0 ? (
        <Card>
          <EmptyState icon={<CheckCircle2 className="size-8" />} title={t('all_done')} body={t('all_done_hint')} />
        </Card>
      ) : (
        <div className="flex flex-col gap-10">
          {groups.map(({ priority, items }) => (
            <section key={priority} className="flex flex-col gap-4">
              <div className="flex items-baseline gap-3">
                <h2 className={`font-display text-2xl font-semibold tracking-tight ${priority === 'protection' ? 'text-protect' : 'text-ink'}`}>
                  {t(GROUP_KEY[priority])}
                </h2>
                <span className="font-mono text-sm text-muted">{items.length}</span>
                <span aria-hidden className="h-px flex-1 self-center bg-line" />
              </div>
              <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 sm:gap-4 lg:grid-cols-4 xl:grid-cols-5">
                {items.map((r) => <EventCard key={r.event_id} row={r} href={href(r.event_id)} />)}
              </ul>
            </section>))}
          {paged && rows.length >= limit && (
            <button type="button" onClick={() => setLimit((l) => l + PAGE)} disabled={current.isFetching}
                    className={`${buttonClass('secondary')} self-center`}>
              {t('show_more')}
            </button>)}
        </div>)}
    </div>)
}
