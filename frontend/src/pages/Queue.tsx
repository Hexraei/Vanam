import { Camera, CheckCircle2, ChevronRight, CircleSlash, Clock, ImageOff, LayoutGrid, PawPrint, Play, ShieldAlert } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { Link } from 'react-router'
import { useQueue, useQueueCameras, useTriageSummary } from '../api/queries'
import type { Priority, QueueRow, QueueState } from '../api/types'
import { LabelName } from '../review/LabelName'
import { useT } from '../i18n/useT'
import { buttonClass } from '../ui/buttonClass'
import { Card, EmptyState, PageHeader, SkeletonRows } from '../ui/Card'
import { Chip } from '../ui/Chip'

const GROUPS: Priority[] = ['protection', 'uncertain', 'normal', 'low']
const GROUP_KEY: Record<Priority, string> = {
  protection: 'prio_protection', uncertain: 'prio_uncertain', normal: 'prio_normal', low: 'prio_low',
}
/** Left edge colour per priority, so the order is visible at a glance (never colour alone:
 * every group also has its own heading). */
const EDGE: Record<Priority, string> = {
  protection: 'before:bg-protect', uncertain: 'before:bg-attn', normal: 'before:bg-transparent', low: 'before:bg-transparent',
}
const ATTN_CHIPS = new Set(['no_images_yet', 'partly_analysed', 'clock_fallback', 'time_unknown_chip'])
const tabClass = (active: boolean) => 'min-h-10 rounded-md px-3.5 text-sm font-medium transition-colors duration-100 '
  + (active ? 'bg-surface text-ink shadow-card' : 'text-muted hover:text-ink')
const PAGE = 200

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
      <Link to={href}
        className={`group relative flex min-h-11 items-center gap-3 overflow-hidden rounded-xl border border-line bg-surface p-2 pr-3 shadow-card transition-colors duration-100 before:absolute before:inset-y-0 before:left-0 before:w-1 hover:border-accent/35 hover:bg-accent-tint sm:gap-4 ${EDGE[row.priority]}`}>
        {row.thumb_frame_id !== null
          ? <img src={`/api/frames/${row.thumb_frame_id}/thumb`} alt="" loading="lazy"
                 className="aspect-[4/3] w-24 shrink-0 rounded-lg bg-image-bg object-cover sm:w-28" />
          : <div aria-hidden className="grid aspect-[4/3] w-24 shrink-0 place-items-center rounded-lg bg-image-bg text-muted/60 sm:w-28">
              <ImageOff className="size-5" />
            </div>}
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <div className="font-medium text-ink">
            {row.top ? <LabelName label={row.top} /> : <span className="font-normal text-muted">{t('no_suggestion')}</span>}
          </div>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 text-sm text-muted">
            <span className="inline-flex items-center gap-1">
              <Camera aria-hidden className="size-3.5" />
              <span>{row.camera ?? t('no_camera')}</span>
            </span>
            <span className="inline-flex items-center gap-1">
              <Clock aria-hidden className="size-3.5" />
              <span>{formatTime(row.start_utc, t('time_unknown_chip'))}</span>
            </span>
          </div>
          {row.chips.length > 0 && (
            <div className="mt-0.5 flex flex-wrap gap-1">
              {row.chips.map((chip) => (
                <Chip key={chip} tone={chip === 'second_review_chip' ? 'accent' : ATTN_CHIPS.has(chip) ? 'attn' : 'neutral'}>
                  {t(chip)}
                </Chip>))}
            </div>)}
        </div>
        <ChevronRight aria-hidden className="size-5 shrink-0 text-line-strong transition-colors duration-100 group-hover:text-accent" />
      </Link>
    </li>)
}

function TriageTile({ to, icon, children, count }:
  { to: string, icon: ReactNode, children: ReactNode, count: number }) {
  return (
    <li>
      <Link to={to}
        className="group flex min-h-14 items-center gap-3 rounded-xl border border-line bg-surface px-3 py-2 shadow-card transition-colors duration-100 hover:border-accent/35 hover:bg-accent-tint">
        <span aria-hidden className="grid size-9 shrink-0 place-items-center rounded-lg bg-accent-soft text-accent">{icon}</span>
        <span className="min-w-0 flex-1 text-sm font-medium text-ink">{children}</span>
        <span className="rounded-full bg-surface-2 px-2 py-0.5 text-sm font-semibold tabular-nums text-ink-soft ring-1 ring-line">{count}</span>
      </Link>
    </li>)
}

/** Review queue: state tabs, camera filter, bulk grids, and rows grouped by priority. */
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
    <div className="mx-auto flex w-full max-w-4xl flex-col gap-6 px-4 py-6 sm:px-6 sm:py-8">
      <PageHeader title={t('review_queue')}
        actions={!current.isPending && rows.length > 0 && (
          <Link to={href(groups[0].items[0].event_id)} className={buttonClass('primary', 'lg')}>
            <Play aria-hidden className="size-4 fill-current" />{t('start')}
          </Link>)} />

      <div className="flex flex-wrap items-center gap-3">
        <div role="tablist" className="inline-flex flex-wrap gap-1 rounded-lg bg-line/60 p-1">
          {tabs.map(({ state, label }) => (
            <button key={state} type="button" role="tab" aria-selected={tab === state}
                    className={tabClass(tab === state)} onClick={() => { setTab(state); setLimit(PAGE) }}>
              {label}
            </button>))}
        </div>
        <label className="relative ml-auto flex items-center">
          <Camera aria-hidden className="pointer-events-none absolute left-3 size-4 text-muted" />
          <select aria-label={t('camera')} value={camera} onChange={(e) => { setCamera(e.target.value); setLimit(PAGE) }}
                  className="min-h-11 rounded-lg border border-line-strong bg-surface pl-9 pr-3 text-sm font-medium text-ink shadow-card hover:border-muted/50">
            <option value="">{t('all_cameras')}</option>
            {cameras.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </label>
      </div>

      {hasGrid && (
        <section aria-labelledby="grid-heading" className="flex flex-col gap-3">
          <h2 id="grid-heading" className="flex items-center gap-2 font-semibold text-ink">
            <LayoutGrid aria-hidden className="size-4 text-accent" />{t('triage_grid')}
          </h2>
          <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {triage.empty > 0 && (
              <TriageTile to="/triage?kind=empty" count={triage.empty} icon={<CircleSlash className="size-4" />}>
                {t('triage_empty')}
              </TriageTile>)}
            {triage.species.map((g) => (
              <TriageTile key={g.raw} to={`/triage?${new URLSearchParams({ kind: 'species', label: g.raw })}`}
                          count={g.count} icon={<PawPrint className="size-4" />}>
                <LabelName label={g.label} />
              </TriageTile>))}
          </ul>
        </section>)}

      {current.isPending ? <SkeletonRows n={5} className="h-[5.5rem] rounded-xl" /> : rows.length === 0 ? (
        <Card>
          <EmptyState icon={<CheckCircle2 className="size-7" />} title={t('all_done')} body={t('all_done_hint')} />
        </Card>
      ) : (
        <div className="flex flex-col gap-6">
          {groups.map(({ priority, items }) => (
            <section key={priority} className="flex flex-col gap-2">
              <div className="flex items-center gap-2">
                <h2 className="leading-none">
                  {priority === 'protection'
                    ? <Chip tone="protect" icon={<ShieldAlert aria-hidden className="size-3.5" />}>{t(GROUP_KEY[priority])}</Chip>
                    : <span className="text-sm font-semibold text-ink-soft">{t(GROUP_KEY[priority])}</span>}
                </h2>
                <span className="text-sm tabular-nums text-muted">{items.length}</span>
              </div>
              <ul className="flex flex-col gap-2">
                {items.map((r) => <QueueItem key={r.event_id} row={r} href={href(r.event_id)} />)}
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
