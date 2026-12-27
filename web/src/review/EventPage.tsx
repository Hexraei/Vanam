import { useEffect, useId, useRef, useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import type { DecisionKind, EventDetail, StandingAction } from '../api/types'
import { check } from '../assets/manifest'
import { formatNumber } from '../home/format'
import { t, tCount, type CopyKey } from '../i18n'
import { useHeadingFocus } from '../import/useHeadingFocus'
import { BackLink } from './BackLink'
import {
  cameraName, describeDecisionError, describeError, eventPath, queuePath, timeText, useEvent, useRefreshReview, type Mode,
} from './data'
import {
  NOTE_MAX, acceptable, addSpecies, buildDecision, emptyDraft, removeSpecies, toggleBox, toggleTick, toggleWrong,
  type Added, type Draft,
} from './decision'
import { History } from './History'
import { useShortcuts } from './keys'
import { PhotoStrip } from './PhotoStrip'
import { PhotoViewer } from './PhotoViewer'
import { ShortcutsDialog } from './ShortcutsDialog'
import { SpeciesPicker } from './SpeciesPicker'
import { Suggestions } from './Suggestions'
import { useUndo } from './undo'

const SAVED: Record<DecisionKind, CopyKey> = {
  confirm: 'review.saved_accept', empty: 'review.saved_empty',
  skip: 'review.saved_skip', cant_tell: 'review.saved_reject',
}

function Standing({ standing, onUndo, disabled }: {
  standing: NonNullable<EventDetail['standing']>; onUndo(): void; disabled: boolean
}) {
  const answered: StandingAction[] = ['accept', 'correct', 'mark_empty']
  return (
    <div className="standing">
      <p className={answered.includes(standing.action) ? 'standing__what standing__what--done' : 'standing__what'}>
        {answered.includes(standing.action) && <img src={check} alt="" aria-hidden="true" />}
        {t(`review.standing_${standing.action}`)}
      </p>
      {standing.labels.length > 0 && <p className="standing__labels">{standing.labels.join(', ')}</p>}
      {standing.note && <p className="t-small standing__note">{t('review.standing_note', { note: standing.note })}</p>}
      <p className="t-small review-muted">{t('review.standing_hint')}</p>
      <button type="button" className="action" disabled={disabled} onClick={onUndo}>
        <kbd aria-hidden="true">U</kbd><span>{t('review.undo')}</span>
      </button>
    </div>
  )
}

function EventView({ event: e, mode, camera }: { event: EventDetail; mode: Mode; camera: string | null }) {
  const navigate = useNavigate()
  const refresh = useRefreshReview()
  const undo = useUndo()
  const subId = useId()
  const heading = useHeadingFocus<HTMLHeadingElement>()
  const decisions = useRef<HTMLDivElement>(null)
  const busy = useRef(false)
  const second = mode === 'second_review'
  const [draft, setDraft] = useState<Draft>(emptyDraft)
  const [photo, setPhoto] = useState(0)
  const [marked, setMarked] = useState(0)
  const [showBoxes, setShowBoxes] = useState(true)
  const [zoomed, setZoomed] = useState(false)
  const [guide, setGuide] = useState(false)
  const [hint, setHint] = useState(false)
  const [note, setNote] = useState('')
  const noteId = useId()
  /** Only an explicit `false` takes the decision away: a server that does not say it keeps today's page. */
  const allowed = e.can_decide !== false
  /** `what`: the suggestion just marked "not this", whose question "What is it?" is open. */
  const [picker, setPicker] = useState<{ what: number | null } | null>(null)
  const exit = second ? '/review?state=second_review' : queuePath(camera)
  const nextPath = (id: number | null) => id === null ? exit : eventPath(id, mode, camera)

  const save = useMutation({
    mutationFn: async ({ kind, draft: d }: { kind: DecisionKind; draft: Draft }) => {
      const params = { event_id: e.id }
      if (second) {
        const out = await api.post('/api/events/{event_id}/second-review',
          { labels: d.added.map((a) => a.key) }, { params })
        return { next: out.next_event_id, actionId: null }
      }
      const body = buildDecision(d, kind, e.suggestions, e.standing?.id ?? null, note)
      const out = await api.post('/api/events/{event_id}/decision', body, { params, query: { camera } })
      return { next: out.next_event_id, actionId: out.action_id }
    },
    onSuccess: ({ next, actionId }, { kind }) => {
      const to = nextPath(next)
      if (actionId !== null) undo.offer({ eventId: e.id, actionId, text: SAVED[kind] }, to.split('?')[0])
      void navigate(to)
    },
    onSettled: () => { busy.current = false; refresh() },
  })
  const undoOwn = useMutation({
    mutationFn: (actionId: number) =>
      api.post('/api/events/{event_id}/undo', { action_id: actionId }, { params: { event_id: e.id } }),
    onSuccess: () => { setDraft(emptyDraft); heading.current?.focus() },
    onSettled: () => { busy.current = false; refresh() },
  })
  const putBack = useMutation({
    mutationFn: (undoIt: boolean) => api.post(
      undoIt ? '/api/events/{event_id}/put-back/undo' : '/api/events/{event_id}/put-back', undefined, { params: { event_id: e.id } }),
    onSettled: () => { busy.current = false; refresh() },
  })
  const pending = save.isPending || undoOwn.isPending || putBack.isPending
  const canJudge = allowed && !e.blind && !pending
  const error = save.error ?? undoOwn.error ?? putBack.error

  // A closed picker takes the focus with it: put it back next to where the answer is given.
  const pickerOpen = picker !== null
  const wasOpen = useRef(false)
  useEffect(() => {
    if (wasOpen.current && !pickerOpen) decisions.current?.querySelector('button')?.focus()
    wasOpen.current = pickerOpen
  }, [pickerOpen])

  function change(next: Draft) {
    setHint(false)
    setDraft(next)
  }
  function send(kind: DecisionKind, d: Draft = draft) {
    if (busy.current) return
    busy.current = true
    undoOwn.reset()
    save.mutate({ kind, draft: d })
  }
  function accept() {
    if (!canJudge) return
    const d = acceptable(draft, e.suggestions)
    if (d) send('confirm', d)
    else if (e.suggestions.some((s) => !draft.wrong.has(s.id))) setHint(true)
    else setPicker({ what: null })
  }
  function setAside() {
    if (pending || !allowed) return
    if (second) void navigate(nextPath(e.next_event_id)) // nothing to save: a second review is given or not
    else send('skip')
  }
  function togglePutBack(undoIt: boolean) {
    if (busy.current || pending || second || !allowed) return
    busy.current = true
    putBack.reset()
    putBack.mutate(undoIt)
  }
  function undoStanding() {
    if (!e.standing && e.put_back === true) { togglePutBack(true); return }
    if (busy.current || pending || second || !allowed || !e.standing) return
    busy.current = true
    save.reset()
    undoOwn.mutate(e.standing.id)
  }
  function notThis(index: number) {
    const s = e.suggestions[index]
    if (!s || !canJudge) return
    setMarked(index)
    change(toggleWrong(draft, s.id))
    setPicker(draft.wrong.has(s.id) ? null : { what: s.id })
  }
  function tick(index: number) {
    const s = e.suggestions[index]
    if (!s || !canJudge) return
    setMarked(index)
    change(toggleTick(draft, s.id))
  }
  function picked(a: Added) {
    const next = addSpecies(draft, a)
    change(next)
    setPicker(null)
    if (picker?.what != null) send('confirm', next) // "not this", then the answer: saved together
  }
  function closePicker() {
    // Leaving "What is it?" without an answer takes the mark back that asked it.
    if (picker?.what != null && draft.wrong.has(picker.what)) change(toggleWrong(draft, picker.what))
    setPicker(null)
  }
  const browse = (by: number) => setPhoto((i) => Math.min(Math.max(0, i + by), Math.max(0, e.frames.length - 1)))

  useShortcuts((key) => {
    if (/^[1-9]$/.test(key)) { tick(Number(key) - 1); return true }
    switch (key) {
      case 'ArrowLeft': browse(-1); return true
      case 'ArrowRight': browse(1); return true
      case 'a': case 'Enter': accept(); return true
      case 'c': case '/': if (canJudge) setPicker({ what: null }); return true
      case 'r': notThis(marked); return true
      case 'e': if (canJudge && !second) send('empty'); return true
      case 's': setAside(); return true
      case 'u': case 'ctrl+z': if (!undo.undoLast()) undoStanding(); return true
      case 'b': setShowBoxes((v) => !v); return true
      case 'z': setZoomed((v) => !v); return true
      case '?': setGuide(true); return true
      case 'Escape': if (picker) closePicker(); else void navigate(exit); return true
      default: return false
    }
  })

  const frame = e.frames[Math.min(photo, e.frames.length - 1)]
  const video = e.frames.some((f) => f.t_offset_s !== null)
  return (
    <div className="review">
      <BackLink to={exit} />
      <h1 className="review-title" tabIndex={-1} ref={heading} aria-describedby={subId}>{t('nav.ranger_review')}</h1>
      <p className="review-sub" id={subId}>
        <bdi>{cameraName(e.camera)}</bdi><span aria-hidden="true">/</span>
        <span>{timeText(e.start_utc)}</span><span aria-hidden="true">/</span>
        <span>{tCount(video ? 'review.frames' : 'review.photos', e.frames.length, { n: formatNumber(e.frames.length) })}</span>
        {typeof e.visit_number === 'number' && typeof e.visit_total === 'number' && (
          <><span aria-hidden="true">/</span>
            <span>{t('review.visit_of', { n: formatNumber(e.visit_number), total: formatNumber(e.visit_total) })}</span></>
        )}
      </p>
      {(e.chips.length > 0 || e.frames_agree === true) && (
        <ul className="chips">
          {e.chips.map((c) => <li key={c} className="chip">{t(`review.chip_${c}`)}</li>)}
          {e.frames_agree === true && <li className="chip">{t('review.frames_agree')}</li>}
        </ul>
      )}

      <div className="station">
        <div className="station__photos">
          <PhotoViewer key={frame?.id ?? 'none'} frame={frame} showBoxes={showBoxes} zoomed={zoomed} onZoom={setZoomed}
            chosenBox={draft.detectionId}
            onChooseBox={second ? undefined : (id) => { if (canJudge) change(toggleBox(draft, id)) }} />
          <PhotoStrip frames={e.frames} current={photo} onSelect={setPhoto} />
        </div>

        <div className="station__decision">
          {second ? <p className="t-body review-muted">{t('review.second_intro')}</p> : !e.blind && (
            <Suggestions suggestions={e.suggestions} draft={draft} marked={marked} disabled={pending || !allowed}
              onTick={tick} onWrong={notThis} />
          )}
          {draft.added.length > 0 && (
            <section aria-label={t('review.chosen')}>
              <h2 className="t-small review-muted">{t('review.chosen')}</h2>
              <ul className="added">
                {draft.added.map((a) => (
                  <li key={a.key}>
                    <span className="added__name">{a.name}</span>
                    {a.count !== undefined && (
                      <span className="t-small">{t('review.count_noted', { n: formatNumber(a.count) })}</span>
                    )}
                    <button type="button" className="review-link" disabled={pending}
                      aria-label={t('review.remove_label', { name: a.name })}
                      onClick={() => change(removeSpecies(draft, a.key))}>×</button>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {draft.detectionId !== undefined && <p className="t-small" role="status">{t('review.box_chosen')}</p>}
          <div role="alert">
            {error && <p className="review-error">{t(describeDecisionError(error))}</p>}
            {hint && <p className="review-error">{t('review.tick_first')}</p>}
          </div>

          {picker ? (
            <SpeciesPicker key={picker.what ?? 'change'} what={picker.what !== null} onPick={picked} onClose={closePicker}
              onCantTell={() => { setPicker(null); send('cant_tell') }} />
          ) : (
            <section className="decision" aria-labelledby={`${subId}-d`}>
              <h2 className="review-section" id={`${subId}-d`}>{t(second ? 'review.second_title' : 'review.decision_title')}</h2>
              {e.standing && <Standing standing={e.standing} onUndo={undoStanding} disabled={pending || !allowed} />}
              {!second && allowed && e.model_empty === true && (
                <div className="standing" role="group" aria-label={t('review.model_empty_title')}>
                  <p className="standing__what">{t('review.model_empty_title')}</p>
                  <p className="t-small review-muted">{t('review.model_empty_note')}</p>
                  <button type="button" className="action" disabled={pending} onClick={() => togglePutBack(false)}>
                    <span>{t('review.put_back')}</span>
                  </button>
                </div>
              )}
              {!second && allowed && e.put_back === true && !e.standing && (
                <div className="standing" role="group" aria-label={t('review.put_back_done')}>
                  <p className="standing__what">{t('review.put_back_done')}</p>
                  <button type="button" className="action" disabled={pending} onClick={() => togglePutBack(true)}>
                    <kbd aria-hidden="true">U</kbd><span>{t('review.undo')}</span>
                  </button>
                </div>
              )}
              {!allowed ? <p className="t-body review-muted" role="status">{t('review.cannot_decide')}</p> : (<>
              {!second && (
                <div className="note">
                  <label className="t-small" htmlFor={noteId}>{t('review.note_label')}</label>
                  <textarea id={noteId} className="review-input review-note" rows={2} maxLength={NOTE_MAX} value={note}
                    aria-describedby={`${noteId}-hint`} disabled={pending} onChange={(ev) => setNote(ev.target.value)} />
                  <span id={`${noteId}-hint`} className="t-small review-muted">
                    {t('review.note_hint', { max: formatNumber(NOTE_MAX) })}
                  </span>
                </div>
              )}
              <div className="decision__actions" ref={decisions}>
                <button type="button" className="action action--primary" disabled={!canJudge} onClick={accept}>
                  <kbd aria-hidden="true">A</kbd><span>{t(second ? 'review.save_second' : 'review.accept')}</span>
                </button>
                <button type="button" className="action" disabled={!canJudge} onClick={() => setPicker({ what: null })}>
                  <kbd aria-hidden="true">C</kbd>
                  <span>{t(e.suggestions.length > 0 ? 'review.change' : 'review.choose')}</span>
                </button>
                {!second && (
                  <button type="button" className="action" disabled={!canJudge} onClick={() => send('empty')}>
                    <kbd aria-hidden="true">E</kbd><span>{t('review.nothing_there')}</span>
                  </button>
                )}
                <button type="button" className="action" disabled={pending} onClick={setAside}>
                  <kbd aria-hidden="true">S</kbd><span>{t(second ? 'review.next_one' : 'review.set_aside')}</span>
                </button>
              </div>
              </>)}
            </section>
          )}
        </div>
      </div>

      <History eventId={e.id} enabled={!second} />

      <div className="review-foot">
        {e.frames.length > 1 && <span className="t-small review-muted"><kbd>←</kbd> <kbd>→</kbd> {t('review.keys_browse')}</span>}
        <button type="button" className="review-link" onClick={() => setGuide(true)}>{t('review.keys_button')}</button>
      </div>
      {guide && <ShortcutsDialog onClose={() => setGuide(false)} />}
    </div>
  )
}

function Unavailable({ exit, text, onRetry }: { exit: string; text: CopyKey; onRetry?(): void }) {
  return (
    <div className="review">
      <BackLink to={exit} />
      <h1 className="review-title">{t('nav.ranger_review')}</h1>
      <p role="alert" className="review-error">{t(text)}</p>
      {onRetry && <div><button type="button" className="btn btn-secondary" onClick={onRetry}>{t('review.retry')}</button></div>}
    </div>
  )
}

export function EventPage({ mode }: { mode: Mode }) {
  const { id: text = '' } = useParams()
  const [search] = useSearchParams()
  const camera = search.get('camera')
  if (!/^\d{1,9}$/.test(text)) return <Unavailable exit="/review" text="review.event_unknown" />
  return <LoadedEvent key={`${mode}:${text}`} id={Number(text)} mode={mode} camera={camera} />
}

function LoadedEvent({ id, mode, camera }: { id: number; mode: Mode; camera: string | null }) {
  const { data, error, refetch } = useEvent(id, mode, camera)
  if (data) return <EventView event={data} mode={mode} camera={camera} />
  if (error) {
    const key = describeError(error)
    const gone = key === 'review.event_unknown'
    return <Unavailable exit={queuePath(camera)} onRetry={gone ? undefined : () => void refetch()}
      text={gone || key === 'review.err_network' ? key : 'review.event_error'} />
  }
  return <p role="status" className="t-body">{t('review.event_loading')}</p>
}
