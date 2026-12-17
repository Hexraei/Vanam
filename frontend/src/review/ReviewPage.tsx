import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { AlertCircle, ArrowLeft, ChevronDown, ChevronLeft, ChevronRight, ImageOff, Keyboard, ShieldAlert, SquareDashed } from 'lucide-react'
import { Link, Navigate, useNavigate, useParams, useSearchParams } from 'react-router'
import { ApiError, api } from '../api/client'
import { eventQuery, useEvent } from '../api/queries'
import type { DecisionBody, DecisionKind, DecisionResult } from '../api/types'
import { useT } from '../i18n/useT'
import { Chip } from '../ui/Chip'
import { Kbd } from '../ui/Kbd'
import { ActionBar } from './ActionBar'
import type { Action } from './ActionBar'
import { buildDecision, emptyState, enterAction } from './decision'
import type { ReviewState } from './decision'
import { Filmstrip } from './Filmstrip'
import { ImageViewer } from './ImageViewer'
import { commandFor } from './keymap'
import { SpeciesPicker } from './SpeciesPicker'
import type { PickerMode } from './SpeciesPicker'
import { SuggestionList } from './SuggestionList'
import { getUndo } from './undoStore'
import { useAdvance } from './useAdvance'

type Mode = 'review' | 'second_review'
type Send = { to: 'decision', body: DecisionBody } | { to: 'second-review', body: { labels: string[] } }

const ATTN_CHIPS = new Set(['no_images_yet', 'partly_analysed', 'clock_fallback', 'time_unknown_chip'])

function when(iso: string | null): string | null {
  if (!iso) return null
  return new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', hour: '2-digit',
                                            minute: '2-digit', hourCycle: 'h23' }).format(new Date(iso))
}

/** One event: image, suggestions and the decision bar; keyboard first. Keyed by event so
 * every new event starts with nothing ticked. */
export function ReviewPage() {
  const id = Number(useParams().id)
  const [params] = useSearchParams()
  const mode: Mode = params.get('mode') === 'second_review' ? 'second_review' : 'review'
  const camera = params.get('camera')
  return <ReviewEvent key={`${id}:${mode}:${camera}`} id={id} mode={mode} camera={camera} />
}

function ReviewEvent({ id, mode, camera }: { id: number, mode: Mode, camera: string | null }) {
  const t = useT()
  const navigate = useNavigate()
  const client = useQueryClient()
  const event = useEvent(id, mode, camera)
  const e = event.data
  const advance = useAdvance(e, mode, camera)
  const [state, setState] = useState<ReviewState>(emptyState)
  const [frameIndex, setFrameIndex] = useState(0)
  const [focused, setFocused] = useState(0)
  const [showBoxes, setShowBoxes] = useState(true)
  const [picker, setPicker] = useState<PickerMode | null>(null)
  const [answering, setAnswering] = useState<number | null>(null)  // suggestion just marked Wrong
  const busy = useRef(false)
  const second = mode === 'second_review'

  const save = useMutation({
    mutationFn: (s: Send) => api.send<DecisionResult>(
      'POST', `/api/events/${id}/${s.to}${s.to === 'decision' && camera ? `?camera=${encodeURIComponent(camera)}` : ''}`,
      s.body),
    onSuccess: (res, s) => advance(id, res.next_event_id, s.to === 'decision' ? res.action_id : null),
    // Someone changed the event (or this is a repeat): show the message and reload it.
    onError: (err) => {
      if (err instanceof ApiError && err.status === 409) void client.invalidateQueries({ queryKey: ['event', id] })
    },
    onSettled: () => { busy.current = false },
  })
  const undo = useMutation({
    mutationFn: (actionId: number) => api.send('POST', `/api/events/${id}/undo`, { action_id: actionId }),
    onSuccess: () => advance(id, id, null),
    onError: () => { void client.invalidateQueries({ queryKey: ['event', id] }) },
    onSettled: () => { busy.current = false },
  })

  const blind = e?.blind ?? true
  const suggestions = e?.suggestions ?? []
  const pending = save.isPending || undo.isPending
  const enabled: Record<Action, boolean> = {
    confirm: !pending && !blind,
    wrong: !pending && !blind && !second && suggestions.length > 0,
    empty: !pending && !blind && !second,
    skip: !pending && !!e,
    undo: !pending && !second && !!e?.standing,
  }
  const asPairs = () => suggestions.map((x) => ({ id: x.id, raw: x.label.raw }))

  const send = (kind: DecisionKind, s: ReviewState = state) => {
    if (busy.current || !e) return
    if (second && kind === 'skip') {
      navigate(e.next_event_id === null ? '/review' : `/review/${e.next_event_id}${eventQuery(mode, camera)}`)
      return
    }
    busy.current = true
    save.mutate(second
      ? { to: 'second-review', body: { labels: s.added } }
      : { to: 'decision',
          body: { ...buildDecision(s, kind, asPairs()), expected_action_id: e.standing?.id ?? null } })
  }

  // With a box chosen, the decision ties exactly one label to it (single-label correct).
  const toggle = (sid: number) => setState((st) => {
    const ticked = new Set(st.detectionId === undefined ? st.ticked : [])
    if (st.ticked.has(sid)) ticked.delete(sid)
    else ticked.add(sid)
    return { ...st, ticked, added: st.detectionId === undefined ? st.added : [] }
  })
  const chooseBox = (d: number) => setState((st) => (st.detectionId === d
    ? { ...st, detectionId: undefined }
    : { ...st, detectionId: d, ticked: new Set(), added: st.added.slice(-1) }))
  const pickSpecies = (key: string, count?: number) => {
    const counts = { ...state.counts }
    if (count !== undefined) counts[key] = count
    const added = state.detectionId !== undefined ? [key]
      : state.added.includes(key) ? state.added : [...state.added, key]
    const next = { ...state, added, counts,
                   ticked: state.detectionId !== undefined ? new Set<number>() : state.ticked }
    setState(next)
    const isAnswer = picker === 'what_is_it'
    setPicker(null)
    setAnswering(null)
    if (isAnswer) send('confirm', next)  // Wrong → "What is it?" → species saves at once
  }

  const run = (action: Action | 'tick' | 'picker', n?: number) => {
    if (busy.current || !e) return
    if (action === 'tick' && n !== undefined && !blind) {
      const s = suggestions[n - 1]
      if (s && !state.wrong.has(s.id)) toggle(s.id)
      if (s) setFocused(n - 1)
    } else if (action === 'picker' && !blind) setPicker('add')
    else if (action === 'confirm' && enabled.confirm) {
      if (enterAction(state) === 'picker') setPicker('add')
      else send('confirm')
    } else if (action === 'wrong' && enabled.wrong) {
      const s = suggestions[focused]
      if (!s) return
      if (state.wrong.has(s.id)) {  // R again on a struck suggestion takes the mark back
        unmarkWrong(s.id)
        return
      }
      setState((st) => ({ ...st, wrong: new Set(st.wrong).add(s.id) }))
      setAnswering(s.id)
      setPicker('what_is_it')
    } else if (action === 'empty' && enabled.empty) send('empty')
    else if (action === 'skip' && enabled.skip) send('skip')
    else if (action === 'undo' && enabled.undo && e.standing) { busy.current = true; undo.mutate(e.standing.id) }
  }
  const unmarkWrong = (sid: number) => setState((st) => {
    const wrong = new Set(st.wrong)
    wrong.delete(sid)
    return { ...st, wrong }
  })
  const closePicker = () => {
    // Leaving "What is it?" unanswered takes back the Wrong mark that opened it.
    if (picker === 'what_is_it' && answering !== null) unmarkWrong(answering)
    setAnswering(null)
    setPicker(null)
  }

  const runRef = useRef(run)
  useEffect(() => { runRef.current = run })
  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      const cmd = commandFor(ev)
      if (!cmd || ev.defaultPrevented) return
      if (cmd.type === 'undo' && getUndo()) return  // the toast undoes the previous save
      ev.preventDefault()
      const frames = event.data?.frames.length ?? 0
      if (cmd.type === 'tick') runRef.current('tick', cmd.n)
      else if (cmd.type === 'prev') setFrameIndex((i) => Math.max(0, i - 1))
      else if (cmd.type === 'next') setFrameIndex((i) => Math.min(Math.max(0, frames - 1), i + 1))
      else if (cmd.type === 'boxes') setShowBoxes((b) => !b)
      else if (cmd.type === 'back') navigate('/review')
      else runRef.current(cmd.type)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [event.data, navigate])

  if (event.error instanceof ApiError && event.error.status === 404) return <Navigate to="/review" replace />
  if (!e) return null

  const frame = e.frames[Math.min(frameIndex, e.frames.length - 1)]
  const error = save.error ?? undo.error
  const shownIndex = Math.min(frameIndex, Math.max(0, e.frames.length - 1))
  const hasBoxes = !!frame && frame.boxes.length > 0
  const navBtn = 'absolute top-1/2 grid size-12 -translate-y-1/2 place-items-center rounded-full bg-stage/70 text-white ring-1 ring-white/15 backdrop-blur transition-colors duration-100 hover:bg-stage disabled:opacity-0'
  const chipTone = (c: string) => c === 'second_review_chip' ? 'accent' as const : ATTN_CHIPS.has(c) ? 'attn' as const : 'dark' as const

  return (
    <div className="flex h-full flex-col overflow-y-auto lg:flex-row lg:overflow-hidden">
      <section aria-label="Image" className="on-stage flex shrink-0 flex-col bg-stage text-white lg:min-h-0 lg:min-w-0 lg:flex-1">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-3 pt-3 sm:px-5">
          <Link to="/review" aria-label={t('app_queue')}
                className="grid size-11 shrink-0 place-items-center rounded-full text-white/75 ring-1 ring-stage-line transition-colors duration-100 hover:bg-white/10 hover:text-white">
            <ArrowLeft aria-hidden className="size-5" />
          </Link>
          <div className="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-1">
            <span className="inline-flex items-center gap-2 font-mono text-sm font-semibold">
              {e.priority === 'protection' && <ShieldAlert aria-hidden className="size-4 self-center text-[#ff8a80]" />}
              {e.camera ?? t('no_camera')}
            </span>
            {when(e.start_utc) && <span className="font-mono text-sm text-stage-muted">{when(e.start_utc)}</span>}
          </div>
          {e.chips.length > 0 && (
            <div className="flex flex-wrap gap-1 sm:ml-auto">
              {e.chips.map((c) => <Chip key={c} tone={chipTone(c)}>{t(c)}</Chip>)}
            </div>)}
        </div>

        <div className="relative h-[52vh] min-h-64 px-3 py-3 sm:px-5 lg:h-auto lg:min-h-0 lg:flex-1">
          {frame
            ? <ImageViewer key={frame.id} frame={frame} showBoxes={showBoxes}
                selectedBox={state.detectionId} onBoxClick={second ? undefined : chooseBox} />
            : <div aria-hidden className="grid h-full place-items-center rounded-2xl bg-image-bg text-stage-muted/60">
                <ImageOff className="size-10" />
              </div>}
          {e.frames.length > 1 && (
            <>
              <button type="button" aria-label={t('prev_photo')} className={`${navBtn} left-5 sm:left-7`}
                      disabled={shownIndex === 0} onClick={() => setFrameIndex(Math.max(0, shownIndex - 1))}>
                <ChevronLeft aria-hidden className="size-6" />
              </button>
              <button type="button" aria-label={t('next_photo')} className={`${navBtn} right-5 sm:right-7`}
                      disabled={shownIndex >= e.frames.length - 1}
                      onClick={() => setFrameIndex(Math.min(e.frames.length - 1, shownIndex + 1))}>
                <ChevronRight aria-hidden className="size-6" />
              </button>
            </>)}
        </div>

        {frame && (e.frames.length > 1 || hasBoxes) && (
          <div className="flex items-center gap-3 border-t border-stage-line px-3 py-2 sm:px-5">
            {e.frames.length > 1 && (
              <span className="shrink-0 font-mono text-xs text-stage-muted">{shownIndex + 1}/{e.frames.length}</span>)}
            <Filmstrip frames={e.frames} current={shownIndex} onSelect={setFrameIndex} />
            {hasBoxes && (
              <button type="button" aria-pressed={showBoxes} onClick={() => setShowBoxes((b) => !b)}
                      className={`ml-auto inline-flex min-h-10 shrink-0 items-center gap-1.5 rounded-full px-3.5 text-sm font-semibold transition-colors duration-100 ${
                        showBoxes ? 'bg-sun text-ink' : 'text-white/80 ring-1 ring-stage-line hover:bg-white/10'}`}>
                <SquareDashed aria-hidden className="size-4" />{t('show_boxes')}
                <Kbd tone={showBoxes ? 'onAccent' : 'dark'} className="ml-0.5">B</Kbd>
              </button>)}
          </div>)}
      </section>

      <aside className="flex flex-col bg-bg lg:w-[25rem] lg:shrink-0 lg:border-l lg:border-line">
        <div className="scroll-quiet flex flex-col gap-4 p-4 sm:p-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto">
          {!blind && (
            <div className="flex flex-col gap-3">
              <div>
                <h2 className="font-display text-2xl font-semibold tracking-tight text-ink">{t(second ? 'add_species' : 'suggestions')}</h2>
                {second && <p className="mt-1 text-sm text-muted">{t('second_review_hint')}</p>}
              </div>
              <SuggestionList suggestions={suggestions} ticked={state.ticked} wrong={state.wrong}
                focused={focused} added={state.added} disabled={pending}
                onToggle={toggle} onFocus={setFocused} onAdd={() => setPicker('add')}
                onRemoveAdded={(l) => setState((st) => ({ ...st, added: st.added.filter((x) => x !== l) }))} />
              {picker && (
                <SpeciesPicker mode={picker} onPick={pickSpecies} onClose={closePicker}
                  onCantTell={() => { setPicker(null); send('cant_tell') }} />)}
            </div>)}
          {error && (
            <div role="alert" className="flex items-start gap-2 rounded-xl bg-attn-bg px-3.5 py-3 text-sm text-attn ring-1 ring-inset ring-attn/25">
              <AlertCircle aria-hidden className="mt-0.5 size-4 shrink-0" />
              <span>{error instanceof ApiError ? error.message : String(error)}</span>
            </div>)}
          <KeyHelp />
        </div>
        <div className="sticky bottom-0 border-t border-line bg-bg/95 p-3 backdrop-blur sm:p-4">
          <ActionBar enabled={enabled} onAction={(a) => run(a)} />
        </div>
      </aside>
    </div>)
}

/** Short list of the review keys, folded away so it never crowds the suggestions. */
function KeyHelp() {
  const t = useT()
  const rows: [string, string][] = [
    ['1-9', t('key_tick')], ['/', t('add_species')], ['← →', t('key_photos')],
    ['B', t('show_boxes')], ['Esc', t('app_queue')],
  ]
  return (
    <details className="group mt-auto hidden rounded-2xl border border-line text-sm sm:block">
      <summary className="flex min-h-11 cursor-pointer list-none items-center gap-2 px-3.5 font-semibold text-ink-soft [&::-webkit-details-marker]:hidden">
        <Keyboard aria-hidden className="size-4 text-muted" />{t('keys')}
        <ChevronDown aria-hidden className="ml-auto size-4 text-muted transition-transform duration-100 group-open:rotate-180" />
      </summary>
      <dl className="grid grid-cols-[auto_1fr] items-center gap-x-3 gap-y-1.5 px-3.5 pb-3.5">
        {rows.map(([k, label]) => (
          <div key={k} className="contents">
            <dt><Kbd>{k}</Kbd></dt>
            <dd className="text-muted">{label}</dd>
          </div>))}
      </dl>
    </details>)
}
