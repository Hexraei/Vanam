import { useEffect, useRef, useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Navigate, useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import type { TriageKind, TriageSaved } from '../api/types'
import { formatNumber } from '../home/format'
import { t } from '../i18n'
import { BackLink } from './BackLink'
import { cameraName, describeError, labelName, timeText, useGridPage, useRefreshReview } from './data'
import { useShortcuts } from './keys'
import { Modal } from './Modal'
import { Photo } from './Photo'

/** Many simple events at once: likely empty ones, or one species. Nothing is decided until the save. */
export function GridPage() {
  const [search] = useSearchParams()
  const kind = search.get('kind')
  const label = search.get('label')
  if (kind === 'empty') return <Grid kind="empty" label={null} />
  if (kind === 'species' && label) return <Grid key={label} kind="species" label={label} />
  return <Navigate to="/review" replace />
}

interface Result { text: string; saved: TriageSaved[] }

function Grid({ kind, label }: { kind: TriageKind; label: string | null }) {
  const navigate = useNavigate()
  const refresh = useRefreshReview()
  const page = useGridPage(kind, label)
  const rows = page.data?.rows ?? []
  /** Taken out by the reviewer. */
  const [separate, setSeparate] = useState<ReadonlySet<number>>(new Set())
  /** Whether the photo of an event could be shown: nobody decides on a photo they did not get. */
  const [seen, setSeen] = useState<Readonly<Record<number, boolean>>>({})
  const [at, setAt] = useState(0)
  const [enlarged, setEnlarged] = useState(false)
  const [result, setResult] = useState<Result | null>(null)
  const tiles = useRef<(HTMLButtonElement | null)[]>([])
  const busy = useRef(false)

  const current = Math.min(at, Math.max(0, rows.length - 1))
  const photosReady = rows.every((r) => r.thumb_frame_id === null || r.event_id in seen)
  const batch = rows.filter((r) => seen[r.event_id] === true && !separate.has(r.event_id))
  const top = rows[0]?.top
  const name = top ? labelName(top) : label ?? ''

  const refusedText = (n: number) => n > 0 ? ` ${t('grid.refused', { n: formatNumber(n) })}` : ''
  const settled = () => { busy.current = false; refresh() }
  const decide = useMutation({
    mutationFn: (event_ids: number[]) =>
      api.post('/api/triage/decide', { kind, ...(label === null ? {} : { label }), event_ids }),
    onSuccess: ({ saved, refused }) => {
      setResult({ saved, text: t('grid.saved', { n: formatNumber(saved.length) }) + refusedText(refused.length) })
      setAt(0)
    },
    onSettled: settled,
  })
  const undo = useMutation({
    mutationFn: (actions: TriageSaved[]) => api.post('/api/triage/undo', { actions }),
    onSuccess: ({ undone, refused }) =>
      setResult({ saved: [], text: t('grid.undone', { n: formatNumber(undone.length) }) + refusedText(refused.length) }),
    onSettled: settled,
  })
  const waiting = decide.isPending || undo.isPending || page.isFetching
  const canSave = !waiting && photosReady && batch.length > 0
  const error = decide.error ?? undo.error

  function save() {
    if (!canSave || busy.current) return
    busy.current = true
    undo.reset()
    decide.mutate(batch.map((r) => r.event_id))
  }
  function undoLast() {
    if (waiting || busy.current || !result || result.saved.length === 0) return
    busy.current = true
    decide.reset()
    undo.mutate(result.saved)
  }
  function toggle(index: number) {
    const id = rows[index]?.event_id
    if (id === undefined) return
    setAt(index)
    setSeparate((old) => {
      const next = new Set(old)
      if (!next.delete(id)) next.add(id)
      return next
    })
  }
  function move(by: number) {
    const next = Math.min(Math.max(0, current + by), rows.length - 1)
    if (next < 0) return
    setAt(next)
    tiles.current[next]?.focus()
  }
  const columns = () => {
    const y = tiles.current[0]?.offsetTop
    return Math.max(1, tiles.current.slice(0, rows.length).filter((el) => el?.offsetTop === y).length)
  }

  // On arrival and after each save the first photo is ready for the keyboard.
  const firstId = rows[0]?.event_id
  useEffect(() => { if (firstId !== undefined) tiles.current[0]?.focus() }, [firstId])

  useShortcuts((key) => {
    switch (key) {
      case 'ArrowRight': move(1); return true
      case 'ArrowLeft': move(-1); return true
      case 'ArrowDown': move(columns()); return true
      case 'ArrowUp': move(-columns()); return true
      case ' ': case 'x': toggle(current); return true
      case 'Enter': save(); return true
      case 'u': case 'ctrl+z': undoLast(); return true
      case 'z': if (rows.length > 0) setEnlarged(true); return true
      case 'Escape': void navigate('/review'); return true
      default: return false
    }
  })

  return (
    <div className="review">
      <BackLink to="/review" />
      <h1 className="review-title">{kind === 'empty' ? t('grid.title_empty') : t('grid.title_species', { name })}</h1>
      <p className="review-sub">{t(kind === 'empty' ? 'grid.intro_empty' : 'grid.intro_species')}</p>

      {page.isPending && <p role="status" className="t-body">{t('grid.loading')}</p>}
      {page.isError && (
        <div role="alert" className="review-error">
          <p>{t('grid.error')}</p>
          <button type="button" className="btn btn-secondary" onClick={() => void page.refetch()}>{t('review.retry')}</button>
        </div>
      )}
      {page.data && rows.length === 0 && <p className="review-empty">{t('grid.none')}</p>}

      <ul className="tiles" data-shortcuts="all">
        {rows.map((r, i) => {
          const missing = r.thumb_frame_id === null || seen[r.event_id] === false
          const out = missing || separate.has(r.event_id)
          return (
            <li key={r.event_id}>
              <button type="button" className="tile" tabIndex={i === current ? 0 : -1} aria-pressed={out} aria-disabled={missing}
                ref={(el) => { tiles.current[i] = el }}
                aria-label={t('grid.tile', { camera: cameraName(r.camera), time: timeText(r.start_utc) })}
                onFocus={() => setAt(i)} onClick={() => toggle(i)}>
                <span className="tile__photo">
                  <Photo frameId={r.thumb_frame_id} thumb className="tile__img"
                    onShown={() => setSeen((s) => ({ ...s, [r.event_id]: true }))}
                    onMissing={() => setSeen((s) => ({ ...s, [r.event_id]: false }))} />
                  {out && <span className="tile__out">{t(missing ? 'grid.no_photo' : 'grid.separate')}</span>}
                </span>
                <span className="tile__camera"><bdi>{cameraName(r.camera)}</bdi></span>
                <span className="t-small review-muted">
                  {timeText(r.start_utc)}{kind === 'empty' && ` / ${t('review.no_suggestion')}`}
                </span>
              </button>
            </li>
          )
        })}
      </ul>

      {error && <p role="alert" className="review-error">{t(describeError(error))}</p>}
      <div className="grid-foot">
        <p className="grid-foot__status" role="status">
          {result && <span>{result.text}</span>}
        </p>
        {result && result.saved.length > 0 && (
          <button type="button" className="review-link" disabled={waiting} onClick={undoLast}>
            {t('review.undo')} <kbd aria-hidden="true">U</kbd>
          </button>
        )}
        {rows.length > 0 && (
          <>
            <span className="t-small review-muted">
              {t('grid.shown', { n: formatNumber(rows.length), total: formatNumber(page.data?.total ?? 0) })}
            </span>
            <button type="button" className="review-link" onClick={() => setEnlarged(true)}>
              {t('grid.enlarge')} <kbd aria-hidden="true">Z</kbd>
            </button>
            <button type="button" className="btn review-btn" disabled={!canSave} onClick={save}>
              {kind === 'empty' ? t('grid.save_empty', { n: formatNumber(batch.length) })
                : t('grid.save_species', { n: formatNumber(batch.length), name })}
            </button>
          </>
        )}
      </div>
      {rows.length > 0 && (
        <p className="t-small review-muted grid-keys">
          <span><kbd>{t('grid.key_arrows')}</kbd> {t('grid.keys_move')}</span>
          <span><kbd>{t('grid.key_space')}</kbd> {t('grid.separate')}</span>
          <span><kbd>{t('grid.key_enter')}</kbd> {t('grid.keys_save')}</span>
        </p>
      )}

      {enlarged && rows[current] && (
        <Modal label={t('grid.enlarged')} className="enlarged" onClose={() => setEnlarged(false)}>
          <Photo frameId={rows[current].thumb_frame_id} className="enlarged__img" />
          <button type="button" className="btn review-btn" onClick={() => setEnlarged(false)}>{t('review.close')}</button>
        </Modal>
      )}
    </div>
  )
}
