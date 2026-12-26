import { useState } from 'react'
import type { ArchiveRef, ArchiveRow } from '../api/types'
import { useSession } from '../auth/SessionProvider'
import { formatNumber } from '../home/format'
import { t, tCount } from '../i18n'
import {
  MAX_BATCH, canArchive, canAudit, describeError, placeAndTime, useArchiveEvents, useCandidates, useRestore,
  useShortcuts,
} from './data'
import { Header, Key, LoadError, Loading, Pager, Photo, Row } from './parts'

function Tile({ row, checked, onToggle, onOpen }:
  { row: ArchiveRow; checked: boolean; onToggle?(): void; onOpen(): void }) {
  // Nobody can select an event before its photo is on screen.
  const [ready, setReady] = useState(false)
  const id = row.event_id
  return (
    <li className="archive-tile">
      <button type="button" className="archive-tile__open" aria-label={t('archive.open_full', { id })} onClick={onOpen}>
        <Photo className="archive-tile__photo" alt="" src={`/api/frames/${row.thumb_frame_id}/thumb`} onReady={setReady} />
      </button>
      <label className="archive-tile__name">
        {onToggle && (
          <input type="checkbox" checked={checked} disabled={!ready && !checked} onChange={onToggle}
            aria-label={t('archive.select', { id })} />
        )}
        <span>{t('archive.event', { id })}</span>
      </label>
      <p className="archive-tile__meta">{placeAndTime(row)}</p>
      <p className="archive-tile__meta">
        {t('archive.no_box')} / {tCount('archive.photos', row.frame_ids.length, { n: formatNumber(row.frame_ids.length) })}
      </p>
    </li>
  )
}

/** Every photo of one event at full size. */
function FullImages({ row, checked, onToggle, onBack }:
  { row: ArchiveRow; checked: boolean; onToggle?(): void; onBack(): void }) {
  const total = row.frame_ids.length
  const [shown, setShown] = useState<ReadonlySet<number>>(new Set())
  return (
    <div className="archive">
      <Header title={t('archive.event', { id: row.event_id })} sub={t('archive.full_sub')} onBack={onBack} />
      <p className="archive__sub">{placeAndTime(row)}</p>
      {row.frame_ids.map((f, i) => (
        <Photo key={f} className="archive-full" src={`/api/frames/${f}`}
          alt={t('archive.photo_alt', { n: i + 1, total, id: row.event_id })}
          onReady={(ok) => { if (ok) setShown((s) => new Set(s).add(f)) }} />
      ))}
      <p className="archive__sub">{t('archive.full_hint')}</p>
      <div className="archive-actions">
        {onToggle && (
          <button type="button" className="archive-link" disabled={!checked && shown.size < total} onClick={onToggle}>
            {t(checked ? 'archive.full_unselect' : 'archive.full_select')}
          </button>
        )}
        <button type="button" className="btn btn-primary archive-main" onClick={onBack}>{t('archive.full_back')}</button>
      </div>
    </div>
  )
}

export function Empties() {
  const { user, mock } = useSession()
  const [offset, setOffset] = useState(0)
  const [selected, setSelected] = useState<ReadonlySet<number>>(new Set())
  const [open, setOpen] = useState<ArchiveRow | null>(null)
  const [last, setLast] = useState<ArchiveRef[]>([])
  const [note, setNote] = useState('')
  const list = useCandidates(offset)
  const archive = useArchiveEvents()
  const restore = useRestore()
  const writes = canArchive(user.role)
  const busy = archive.isPending || restore.isPending

  const toggle = (id: number) => setSelected((s) => {
    const next = new Set(s)
    if (!next.delete(id)) next.add(id)
    return next
  })

  function send() {
    setNote('')
    setLast([])
    restore.reset()
    archive.mutate([...selected], {
      onSuccess: ({ archived }) => {
        setLast(archived)
        setNote(tCount('archive.archived', archived.length, { n: formatNumber(archived.length) }))
        setOffset(0)
      },
      // The list is read again; ticks made on the old one no longer count.
      onSettled: () => setSelected(new Set()),
    })
  }

  function undo() {
    if (busy) return
    archive.reset()
    restore.mutate(last, {
      onSuccess: ({ restored, refused }) => {
        setLast([])
        setNote([
          restored.length > 0 && tCount('archive.undone', restored.length, { n: formatNumber(restored.length) }),
          refused.length > 0 && t('archive.undo_partly', { n: formatNumber(refused.length) }),
        ].filter(Boolean).join(' '))
      },
    })
  }
  useShortcuts({ u: last.length > 0 ? undo : undefined })

  if (open) {
    return (
      <FullImages row={open} checked={selected.has(open.event_id)} onBack={() => setOpen(null)}
        onToggle={writes ? () => toggle(open.event_id) : undefined} />
    )
  }
  const data = list.data
  const error = archive.error ?? restore.error
  const n = selected.size
  return (
    <div className="archive">
      <Header title={t('archive.title')} sub={t('archive.sub')} back="/" />
      <div className="archive-status" role="status">
        {note && <p>{note}</p>}
        {last.length > 0 && (
          <button type="button" className="archive-link" disabled={busy} onClick={undo} aria-keyshortcuts="U">
            <Key>U</Key>{t('archive.undo')}
          </button>
        )}
      </div>
      {error && <p role="alert" className="archive-alert">{t(describeError(error))}</p>}
      {data ? (
        <>
          {data.rows.length === 0 ? (
            <div className="archive-empty">
              <p>{t('archive.none')}</p>
              <p className="archive__sub">{t('archive.none_hint')}</p>
            </div>
          ) : (
            <ul className="archive-grid" aria-label={t('archive.title')}>
              {data.rows.map((row) => (
                <Tile key={row.event_id} row={row} checked={selected.has(row.event_id)} onOpen={() => setOpen(row)}
                  onToggle={writes ? () => toggle(row.event_id) : undefined} />
              ))}
            </ul>
          )}
          <Pager offset={offset} total={data.total} onGo={setOffset} />
          {data.not_fully_analysed > 0 && (
            <p className="archive__small">{tCount('archive.left_out_partly', data.not_fully_analysed,
              { n: formatNumber(data.not_fully_analysed) })}</p>
          )}
          {data.photos_not_checked > 0 && (
            <p className="archive__small">{tCount('archive.left_out_unchecked', data.photos_not_checked,
              { n: formatNumber(data.photos_not_checked) })}</p>
          )}
        </>
      ) : list.isError ? <LoadError onRetry={() => void list.refetch()} /> : <Loading />}
      <ul className="archive-rows">
        {writes && (
          <Row name={t('archive.manual')} hint={t('archive.manual_hint')}
            value={tCount('archive.selected', n, { n: formatNumber(n) })} />
        )}
        <Row name={t('archive.list_link')} hint={t('archive.list_link_hint')} to="/archive/list" />
        {canAudit(user.role) && (
          <Row name={t('archive.audit_link')} hint={t('archive.audit_link_hint')} to="/archive/audit" />
        )}
        <Row name={t('archive.officer')} hint={t('archive.officer_hint')} value={t('archive.off')} to="/archive/policy" />
      </ul>
      {writes ? (
        <>
          {mock && <p className="archive__small">{t('archive.mock_note')}</p>}
          {n > MAX_BATCH && (
            <p role="alert" className="archive-alert">{t('archive.too_many', { n: formatNumber(MAX_BATCH) })}</p>
          )}
          <div className="archive-actions">
            <button type="button" className="btn btn-primary archive-main" onClick={send}
              disabled={n === 0 || n > MAX_BATCH || busy}>
              {t(archive.isPending ? 'archive.archiving' : 'archive.archive_button')}
            </button>
          </div>
        </>
      ) : <p className="archive__small">{t('archive.read_only')}</p>}
    </div>
  )
}
