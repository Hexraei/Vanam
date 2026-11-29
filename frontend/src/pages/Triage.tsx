import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router'
import { api } from '../api/client'
import { useTriagePage } from '../api/queries'
import type { QueueRow, TriageKind, TriageResult, TriageSaved } from '../api/types'
import { useT } from '../i18n/useT'
import { LabelName } from '../review/LabelName'
import { Button } from '../ui/Button'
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
    <div className="flex h-full flex-col gap-3 p-4">
      <div className="flex flex-wrap items-center gap-3">
        <Link to="/review" aria-label={t('app_queue')}
              className="inline-flex size-11 items-center justify-center rounded-lg text-muted hover:bg-accent-soft hover:text-ink">
          <ArrowLeft aria-hidden className="size-5" />
        </Link>
        <h2 className="text-lg font-semibold">
          {kind === 'empty' ? t('triage_empty') : top ? <LabelName label={top} /> : label}
        </h2>
        {rows.length > 0 && (
          <span className="text-sm text-muted">{t('n_of_total', { n: rows.length, total: page.data?.total ?? 0 })}</span>)}
        {rows.length > 0 && (
          <Button variant="primary" className="ml-auto" disabled={pending || batch.length === 0} onClick={save}>
            {primary} <kbd className="text-xs opacity-70">⏎</kbd>
          </Button>)}
      </div>

      {rows.length === 0 ? (
        <div className="flex flex-col items-center gap-4 py-12">
          <p className="text-lg">{t('all_done')}</p>
          <Link to="/review" className="text-accent underline-offset-2 hover:underline">{t('app_queue')}</Link>
        </div>
      ) : (
        <ul className="grid grid-cols-[repeat(auto-fill,minmax(11rem,1fr))] gap-2 overflow-y-auto">
          {rows.map((r, i) => {
            const out = pulled.has(r.event_id)
            return (
              <li key={r.event_id}>
                <button type="button" aria-pressed={out} tabIndex={i === focus ? 0 : -1}
                        ref={(el) => { tiles.current[i] = el }}
                        aria-label={`${r.camera ?? t('no_camera')} ${when(r.start_utc)}${out ? ` · ${t('review_separately')}` : ''}`}
                        onClick={() => { setFocus(i); toggle(r.event_id) }}
                        className={'relative block aspect-[4/3] w-full overflow-hidden rounded-lg bg-image-bg outline-none '
                          + (i === focus ? 'ring-4 ring-accent ' : '')}>
                  {r.thumb_frame_id !== null && (
                    <img src={`/api/frames/${r.thumb_frame_id}/thumb`} alt="" loading="lazy"
                         className={'size-full object-cover ' + (out ? 'opacity-30' : '')} />)}
                  <span className="absolute inset-x-0 bottom-0 bg-ink/60 px-2 py-0.5 text-left text-xs text-white">
                    {[r.camera, when(r.start_utc)].filter(Boolean).join(' · ')}
                  </span>
                  {out && (
                    <span className="absolute inset-0 flex items-center justify-center p-2 text-sm font-semibold text-ink">
                      {t('review_separately')}
                    </span>)}
                </button>
              </li>)
          })}
        </ul>)}

      <div className="flex flex-wrap gap-x-4 text-xs text-muted">
        <span><kbd>Space</kbd> {t('review_separately')}</span>
        <span><kbd>Z</kbd> {t('enlarge')}</span>
      </div>

      {enlarged && focused?.thumb_frame_id != null && (
        <div role="dialog" aria-modal="true" aria-label={t('enlarge')}
             className="fixed inset-0 z-40 flex items-center justify-center bg-ink/80 p-6"
             onClick={() => setEnlarged(false)}>
          <img src={`/api/frames/${focused.thumb_frame_id}`} alt=""
               className="max-h-full max-w-full rounded-lg object-contain" />
        </div>)}

      {last && (
        <Toast>
          <span>
            {t('saved_n', { n: last.saved.length })}
            {last.refused.length > 0 && ` · ${t('refused_n', { n: last.refused.length })}`}
          </span>
          {last.saved.length > 0 && (
            <button type="button" disabled={pending} onClick={undoLast}
                    className="min-h-11 rounded-md px-3 font-medium text-accent-soft underline-offset-2 hover:underline">
              {t('undo')} <kbd className="text-xs opacity-70">U</kbd>
            </button>)}
        </Toast>)}
      {(decide.error ?? undo.error) && (
        <div role="alert" className="rounded-md bg-attn-bg px-3 py-2 text-attn">
          {String((decide.error ?? undo.error) as Error)}
        </div>)}
    </div>)
}
