import { useMutation, useQueryClient } from '@tanstack/react-query'
import { AlertCircle, ArrowLeft, Check, CheckCircle2, CircleSlash, Info, PawPrint, Undo2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router'
import { api } from '../api/client'
import { useTriagePage } from '../api/queries'
import type { QueueRow, TriageKind, TriageResult, TriageSaved } from '../api/types'
import { useT } from '../i18n/useT'
import { LabelName } from '../review/LabelName'
import { Button } from '../ui/Button'
import { buttonClass } from '../ui/buttonClass'
import { EmptyState } from '../ui/Card'
import { Kbd } from '../ui/Kbd'
import { Toast } from '../ui/Toast'

type Body = { kind: TriageKind, label?: string, event_ids: number[] }

function when(iso: string | null): string {
  if (!iso) return ''
  return new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', hour: '2-digit',
                                            minute: '2-digit', hourCycle: 'h23' }).format(new Date(iso))
}

/** Grid triage: one page of likely-empty events, or of one species burst. Nothing is decided
 * until the reviewer saves; tiles they pull out stay in the queue for one-by-one review. */
export function Triage() {
  const [params] = useSearchParams()
  const kind = params.get('kind')
  const label = params.get('label')
  if (kind !== 'empty' && !(kind === 'species' && label)) return <Navigate to="/review" replace />
  return <TriageGrid key={`${kind}:${label}`} kind={kind} label={kind === 'species' ? label : null} />
}

function TriageGrid({ kind, label }: { kind: TriageKind, label: string | null }) {
  const t = useT()
  const navigate = useNavigate()
  const client = useQueryClient()
  const page = useTriagePage(kind, label)
  const rows = page.data?.rows ?? []
  const [pulled, setPulled] = useState<Set<number>>(new Set())
  const [focus, setFocus] = useState(0)
  const [enlarged, setEnlarged] = useState(false)
  const [last, setLast] = useState<TriageResult | null>(null)
  const tiles = useRef<(HTMLButtonElement | null)[]>([])
  const busy = useRef(false)

  const refresh = () => {
    void client.invalidateQueries({ queryKey: ['triage'] })
    void client.invalidateQueries({ queryKey: ['queue'] })
    void client.invalidateQueries({ queryKey: ['status'] })
  }
  const decide = useMutation({
    mutationFn: (body: Body) => api.send<TriageResult>('POST', '/api/triage/decide', body),
    onSuccess: (res) => { setLast(res); setPulled(new Set()); setFocus(0); refresh() },
    onSettled: () => { busy.current = false },
  })
  const undo = useMutation({
    mutationFn: (actions: TriageSaved[]) => api.send('POST', '/api/triage/undo', { actions }),
    onSuccess: () => { setLast(null); refresh() },
    onSettled: () => { busy.current = false },
  })

  const batch = rows.filter((r) => !pulled.has(r.event_id))
  const top = rows[0]?.top
  const name = top ? (top.common ?? top.scientific ?? top.raw) : (label ?? '')
  const primary = kind === 'empty' ? t('mark_n_empty', { n: batch.length })
    : t('confirm_n_as', { n: batch.length, label: name })
  const pending = decide.isPending || undo.isPending

  const save = () => {
    if (busy.current || pending || batch.length === 0) return
    busy.current = true
    decide.mutate({ kind, ...(label ? { label } : {}), event_ids: batch.map((r) => r.event_id) })
  }
  const undoLast = () => {
    if (busy.current || pending || !last || last.saved.length === 0) return
    busy.current = true
    undo.mutate(last.saved)
  }
  const toggle = (id: number) => setPulled((p) => {
    const next = new Set(p)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    return next
  })
  const columns = () => {
    const first = tiles.current[0]
    if (!first) return 1
    return Math.max(1, tiles.current.filter((el) => el && el.offsetTop === first.offsetTop).length)
  }
  const move = (delta: number) => setFocus((f) => Math.min(Math.max(0, f + delta), Math.max(0, rows.length - 1)))

  const onKey = (ev: KeyboardEvent) => {
    if (ev.defaultPrevented || ev.ctrlKey || ev.metaKey || ev.altKey) return
    const target = ev.target as HTMLElement | null
    if (target && ['INPUT', 'SELECT', 'TEXTAREA'].includes(target.tagName)) return
    const row: QueueRow | undefined = rows[focus]
    const keys: Record<string, () => void> = {
      ArrowRight: () => move(1), ArrowLeft: () => move(-1),
      ArrowDown: () => move(columns()), ArrowUp: () => move(-columns()),
      ' ': () => { if (row) toggle(row.event_id) }, x: () => { if (row) toggle(row.event_id) },
      Enter: save, u: undoLast, z: () => setEnlarged((v) => !v),
      Escape: () => { if (enlarged) setEnlarged(false); else navigate('/review') },
    }
    const fn = keys[ev.key]
    if (!fn) return
    ev.preventDefault()
    fn()
  }
  const keyRef = useRef(onKey)
  useEffect(() => { keyRef.current = onKey })
  useEffect(() => {
    const h = (ev: KeyboardEvent) => keyRef.current(ev)
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [])
  useEffect(() => { tiles.current[focus]?.focus({ preventScroll: false }) }, [focus, rows.length])

  if (page.isPending) return null
  const focused = rows[focus]

  return (
    <div className="on-stage flex h-full flex-col bg-stage text-white">
      <div className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-3 px-3 py-3 sm:px-5">
        <Link to="/review" aria-label={t('app_queue')}
              className="grid size-11 shrink-0 place-items-center rounded-full text-white/75 ring-1 ring-stage-line transition-colors duration-100 hover:bg-white/10 hover:text-white">
          <ArrowLeft aria-hidden className="size-5" />
        </Link>
        <div className="flex min-w-0 items-center gap-3">
          <span aria-hidden className="grid size-10 shrink-0 place-items-center rounded-full bg-white/10 text-sun">
            {kind === 'empty' ? <CircleSlash className="size-5" /> : <PawPrint className="size-5" />}
          </span>
          <div className="min-w-0">
            <h2 className="font-display text-2xl font-semibold leading-tight tracking-tight">
              {kind === 'empty' ? t('triage_empty') : top ? <LabelName label={top} /> : label}
            </h2>
            {rows.length > 0 && (
              <p className="font-mono text-xs text-stage-muted">{t('n_of_total', { n: rows.length, total: page.data?.total ?? 0 })}</p>)}
          </div>
        </div>
        {rows.length > 0 && (
          <Button variant="sun" size="lg" className="ml-auto max-sm:w-full" disabled={pending || batch.length === 0} onClick={save}>
            <Check aria-hidden className="size-5" />{primary} <Kbd tone="onAccent">⏎</Kbd>
          </Button>)}
      </div>

      {rows.length === 0 ? (
        <div className="grid flex-1 place-items-center p-4">
          <EmptyState dark icon={<CheckCircle2 className="size-8" />} title={t('all_done')}
            action={<Link to="/review" className={buttonClass('ghostDark')}>{t('app_queue')}</Link>} />
        </div>
      ) : (
        <div className="scroll-quiet min-h-0 flex-1 overflow-y-auto px-3 pb-4 sm:px-5">
          <p className="mb-3 flex items-center gap-2 text-sm text-stage-muted">
            <Info aria-hidden className="size-4 shrink-0" />{t('triage_hint')}
          </p>
          <ul className="grid grid-cols-2 gap-2 sm:grid-cols-[repeat(auto-fill,minmax(13rem,1fr))] sm:gap-3">
            {rows.map((r, i) => {
              const out = pulled.has(r.event_id)
              return (
                <li key={r.event_id}>
                  <button type="button" aria-pressed={out} tabIndex={i === focus ? 0 : -1}
                          ref={(el) => { tiles.current[i] = el }}
                          aria-label={`${r.camera ?? t('no_camera')} ${when(r.start_utc)}${out ? ` · ${t('review_separately')}` : ''}`}
                          onClick={() => { setFocus(i); toggle(r.event_id) }}
                          className={'relative block aspect-[4/3] w-full overflow-hidden rounded-xl bg-image-bg outline-none transition-shadow duration-100 '
                            + (i === focus ? 'ring-[3px] ring-sun ring-offset-2 ring-offset-stage ' : 'ring-1 ring-stage-line hover:ring-white/40 ')}>
                    {r.thumb_frame_id !== null && (
                      <img src={`/api/frames/${r.thumb_frame_id}/thumb`} alt="" loading="lazy"
                           className={'size-full object-cover transition-opacity duration-100 ' + (out ? 'opacity-20 grayscale' : '')} />)}
                    <span aria-hidden className={`absolute right-2 top-2 grid size-7 place-items-center rounded-full ${
                      out ? 'bg-stage text-white/80 ring-1 ring-white/30' : 'bg-sun text-ink'}`}>
                      {out ? <Undo2 className="size-3.5" /> : <Check className="size-4" />}
                    </span>
                    <span className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-stage/90 to-transparent px-2.5 pb-2 pt-6 text-left font-mono text-[0.6875rem] font-medium text-white">
                      {[r.camera, when(r.start_utc)].filter(Boolean).join(' / ')}
                    </span>
                    {out && (
                      <span className="absolute inset-0 flex items-center justify-center p-2">
                        <span className="rounded-full bg-white px-3 py-1 text-sm font-semibold text-ink">
                          {t('review_separately')}
                        </span>
                      </span>)}
                  </button>
                </li>)
            })}
          </ul>
        </div>)}

      {rows.length > 0 && (
        <div className="hidden shrink-0 flex-wrap items-center gap-x-6 gap-y-1 border-t border-stage-line px-5 py-2.5 text-xs text-stage-muted sm:flex">
          <span className="inline-flex items-center gap-1.5"><Kbd tone="dark">← → ↑ ↓</Kbd>{t('key_move')}</span>
          <span className="inline-flex items-center gap-1.5"><Kbd tone="dark">Space</Kbd>{t('review_separately')}</span>
          <span className="inline-flex items-center gap-1.5"><Kbd tone="dark">Z</Kbd>{t('enlarge')}</span>
          <span className="inline-flex items-center gap-1.5"><Kbd tone="dark">U</Kbd>{t('undo')}</span>
          <span className="inline-flex items-center gap-1.5"><Kbd tone="dark">Esc</Kbd>{t('app_queue')}</span>
        </div>)}

      {enlarged && focused?.thumb_frame_id != null && (
        <div role="dialog" aria-modal="true" aria-label={t('enlarge')}
             className="fixed inset-0 z-40 flex flex-col items-center justify-center gap-3 bg-stage/95 p-6"
             onClick={() => setEnlarged(false)}>
          <img src={`/api/frames/${focused.thumb_frame_id}`} alt=""
               className="max-h-[calc(100%-3rem)] max-w-full rounded-xl object-contain" />
          <span className="font-mono text-sm text-white/80">{[focused.camera, when(focused.start_utc)].filter(Boolean).join(' / ')}</span>
        </div>)}

      {last && (
        <Toast>
          <CheckCircle2 aria-hidden className="size-4 shrink-0 text-sun" />
          <span>
            {t('saved_n', { n: last.saved.length })}
            {last.refused.length > 0 && ` · ${t('refused_n', { n: last.refused.length })}`}
          </span>
          {last.saved.length > 0 && (
            <button type="button" disabled={pending} onClick={undoLast}
                    className="inline-flex min-h-11 items-center gap-2 rounded-full bg-sun px-4 font-semibold text-ink transition-colors duration-100 hover:bg-sun-strong">
              <Undo2 aria-hidden className="size-4" />{t('undo')} <Kbd tone="onAccent">U</Kbd>
            </button>)}
        </Toast>)}
      {(decide.error ?? undo.error) && (
        <div role="alert" className="fixed bottom-6 left-1/2 z-50 flex max-w-[calc(100vw-2rem)] -translate-x-1/2 items-start gap-2 rounded-xl bg-attn-bg px-4 py-2.5 text-sm text-attn ring-1 ring-inset ring-attn/25">
          <AlertCircle aria-hidden className="mt-0.5 size-4 shrink-0" />
          <span>{String((decide.error ?? undo.error) as Error)}</span>
        </div>)}
    </div>)
}
