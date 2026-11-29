import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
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
import { SuggestionList } from './SuggestionList'

type PickerMode = 'add' | 'what_is_it'
const ATTN_CHIPS = new Set(['no_images_yet', 'partly_analysed', 'clock_fallback', 'time_unknown_chip'])

function when(iso: string | null): string | null {
  if (!iso) return null
  return new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', hour: '2-digit',
                                            minute: '2-digit', hourCycle: 'h23' }).format(new Date(iso))
}

/** Inline label entry; Task 13 replaces this with the species combobox. */
function Picker({ mode, onPick, onCantTell, onClose }: {
  mode: PickerMode, onPick: (label: string) => void, onCantTell: () => void, onClose: () => void
}) {
  const t = useT()
  const [text, setText] = useState('')
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (text.trim()) { onPick(text.trim()); setText('') }
  }
  return (
    <form onSubmit={submit} className="flex flex-col gap-2 rounded-lg border border-line p-2">
      <label className="flex flex-col gap-1">
        <span className="text-sm font-medium">{mode === 'what_is_it' ? t('what_is_it') : t('add_species')}</span>
        <input autoFocus value={text} onChange={(e) => setText(e.target.value)}
               onKeyDown={(e) => { if (e.key === 'Escape') onClose() }}
               className="min-h-11 rounded-md border border-line px-3" />
      </label>
      {mode === 'what_is_it' && (
        <button type="button" onClick={onCantTell}
                className="min-h-11 rounded-lg px-3 text-left text-muted hover:bg-accent-soft hover:text-ink">
          {t('cant_tell')}
        </button>)}
    </form>)
}

/** One event: image, suggestions and the decision bar; keyboard first. Keyed by event so
 * every new event starts with nothing ticked. */
export function ReviewPage() {
  const id = Number(useParams().id)
  const [params] = useSearchParams()
  const mode = params.get('mode') === 'second_review' ? 'second_review' : 'review'
  return <ReviewEvent key={`${id}:${mode}`} id={id} mode={mode} />
}

function ReviewEvent({ id, mode }: { id: number, mode: 'review' | 'second_review' }) {
  const t = useT()
  const navigate = useNavigate()
  const client = useQueryClient()
  const event = useEvent(id, mode)
  const [state, setState] = useState<ReviewState>(emptyState)
  const [frameIndex, setFrameIndex] = useState(0)
  const [focused, setFocused] = useState(0)
  const [showBoxes, setShowBoxes] = useState(true)
  const [picker, setPicker] = useState<PickerMode | null>(null)
  const busy = useRef(false)

  const after = () => {
    void client.invalidateQueries({ queryKey: ['queue'] })
    void client.invalidateQueries({ queryKey: ['status'] })
  }
  const decide = useMutation({
    mutationFn: (body: DecisionBody) => api.send<DecisionResult>('POST', `/api/events/${id}/decision`, body),
    onSuccess: (res) => {
      after()
      navigate(res.next_event_id === null ? '/review' : `/review/${res.next_event_id}`)
    },
    onSettled: () => { busy.current = false },
  })
  const undo = useMutation({
    mutationFn: () => api.send('POST', `/api/events/${id}/undo`),
    onSuccess: () => { after(); void client.invalidateQueries({ queryKey: ['event', id] }) },
    onSettled: () => { busy.current = false },
  })

  const e = event.data
  const blind = e?.blind ?? true
  const suggestions = e?.suggestions ?? []
  const pending = decide.isPending || undo.isPending
  const enabled: Record<Action, boolean> = {
    confirm: !pending && !blind,
    wrong: !pending && !blind && suggestions.length > 0,
    empty: !pending && !blind,
    skip: !pending && !!e,
    undo: !pending && !!e?.standing,
  }

  const send = (kind: DecisionKind, s: ReviewState = state) => {
    if (busy.current || !e) return
    busy.current = true
    decide.mutate(buildDecision(s, kind, suggestions.map((x) => ({ id: x.id, raw: x.label.raw }))))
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
  const toggle = (sid: number) => setState((st) => {
    const ticked = new Set(st.ticked)
    if (ticked.has(sid)) ticked.delete(sid)
    else ticked.add(sid)
    return { ...st, ticked }
  })

  const runRef = useRef(run)
  useEffect(() => { runRef.current = run })
  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      const cmd = commandFor(ev)
      if (!cmd) return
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
  const error = decide.error ?? undo.error
  const addLabel = (label: string) => {
    setState((st) => (st.added.includes(label) ? st : { ...st, added: [...st.added, label] }))
    setPicker(null)
  }

  return (
    <div className="flex h-full flex-col">
      <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)_20rem] gap-4 p-4">
        <section aria-label="Image" className="flex min-h-0 flex-col gap-2">
          {frame
            ? <div className="min-h-0 flex-1">
                <ImageViewer key={frame.id} frame={frame} showBoxes={showBoxes} selectedBox={state.detectionId}
                  onBoxClick={(d) => setState((st) => ({ ...st, detectionId: st.detectionId === d ? undefined : d }))} />
              </div>
            : <div aria-hidden className="min-h-0 flex-1 rounded-lg bg-image-bg" />}
          <Filmstrip frames={e.frames} current={frameIndex} onSelect={setFrameIndex} />
        </section>
        <aside className="flex min-h-0 flex-col gap-3 overflow-y-auto">
          <div className="text-sm text-muted">
            {[e.camera ?? t('no_camera'), when(e.start_utc)]
              .filter(Boolean).join(' · ')}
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
            <Picker mode={picker} onPick={addLabel} onClose={() => setPicker(null)}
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
