import { useMutation } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Navigate, useNavigate, useParams, useSearchParams } from 'react-router'
import { ApiError, api } from '../api/client'
import { useEvent } from '../api/queries'
import type { DecisionBody, DecisionKind, DecisionResult } from '../api/types'
import { useT } from '../i18n/useT'
import { Chip } from '../ui/Chip'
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
  return <ReviewEvent key={`${id}:${mode}`} id={id} mode={mode} />
}

function ReviewEvent({ id, mode }: { id: number, mode: Mode }) {
  const t = useT()
  const navigate = useNavigate()
  const event = useEvent(id, mode)
  const e = event.data
  const advance = useAdvance(e, mode)
  const [state, setState] = useState<ReviewState>(emptyState)
  const [frameIndex, setFrameIndex] = useState(0)
  const [focused, setFocused] = useState(0)
  const [showBoxes, setShowBoxes] = useState(true)
  const [picker, setPicker] = useState<PickerMode | null>(null)
  const busy = useRef(false)
  const second = mode === 'second_review'

  const save = useMutation({
    mutationFn: (s: Send) => api.send<DecisionResult>('POST', `/api/events/${id}/${s.to}`, s.body),
    onSuccess: (res, s) => advance(id, res.next_event_id, s.to === 'decision'),
    onSettled: () => { busy.current = false },
  })
  const undo = useMutation({
    mutationFn: () => api.send('POST', `/api/events/${id}/undo`),
    onSuccess: () => advance(id, id, false),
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
    if (second && kind === 'skip') { navigate(e.next_event_id === null ? '/review' : `/review/${e.next_event_id}?mode=second_review`); return }
    busy.current = true
    save.mutate(second
      ? { to: 'second-review', body: { labels: s.added } }
      : { to: 'decision', body: buildDecision(s, kind, asPairs()) })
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
    const answering = picker === 'what_is_it'
    setPicker(null)
    if (answering) send('confirm', next)  // Wrong → "What is it?" → species saves at once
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
      setState((st) => ({ ...st, wrong: new Set(st.wrong).add(s.id) }))
      setPicker('what_is_it')
    } else if (action === 'empty' && enabled.empty) send('empty')
    else if (action === 'skip' && enabled.skip) send('skip')
    else if (action === 'undo' && enabled.undo) { busy.current = true; undo.mutate() }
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

  return (
    <div className="flex h-full flex-col">
      <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)_20rem] gap-4 p-4">
        <section aria-label="Image" className="flex min-h-0 flex-col gap-2">
          {frame
            ? <div className="min-h-0 flex-1">
                <ImageViewer key={frame.id} frame={frame} showBoxes={showBoxes}
                  selectedBox={state.detectionId} onBoxClick={second ? undefined : chooseBox} />
              </div>
            : <div aria-hidden className="min-h-0 flex-1 rounded-lg bg-image-bg" />}
          <Filmstrip frames={e.frames} current={frameIndex} onSelect={setFrameIndex} />
        </section>
        <aside className="flex min-h-0 flex-col gap-3 overflow-y-auto">
          <div className="text-sm text-muted">
            {[e.camera ?? t('no_camera'), when(e.start_utc)].filter(Boolean).join(' · ')}
          </div>
          {e.chips.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {e.chips.map((c) => (
                <Chip key={c} tone={c === 'second_review_chip' ? 'accent' : ATTN_CHIPS.has(c) ? 'attn' : 'neutral'}>
                  {t(c)}
                </Chip>))}
            </div>)}
          {!blind && (
            <SuggestionList suggestions={suggestions} ticked={state.ticked} wrong={state.wrong}
              focused={focused} added={state.added} disabled={pending}
              onToggle={toggle} onFocus={setFocused} onAdd={() => setPicker('add')}
              onRemoveAdded={(l) => setState((st) => ({ ...st, added: st.added.filter((x) => x !== l) }))} />)}
          {picker && (
            <SpeciesPicker mode={picker} onPick={pickSpecies} onClose={() => setPicker(null)}
              onCantTell={() => { setPicker(null); send('cant_tell') }} />)}
          {error && (
            <div role="alert" className="rounded-md bg-attn-bg px-3 py-2 text-attn">
              {error instanceof ApiError ? error.message : String(error)}
            </div>)}
        </aside>
      </div>
      <ActionBar enabled={enabled} onAction={(a) => run(a)} />
    </div>)
}
