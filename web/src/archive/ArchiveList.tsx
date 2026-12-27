import { useState } from 'react'
import type { ArchivedRow } from '../api/types'
import { t } from '../i18n'
import { describeError, placeAndTime, stamp, useArchived, useRestore } from './data'
import { Header, LoadError, Loading, Pager, Photo } from './parts'

function how(row: ArchivedRow): string {
  if (row.archived_at === null) return t('archive.by_unknown')
  const at = stamp(row.archived_at)
  return row.archived_by === null ? t('archive.by_auto', { at }) : t('archive.by_manual', { name: row.archived_by, at })
}

export function ArchiveList() {
  const [offset, setOffset] = useState(0)
  const [note, setNote] = useState('')
  const list = useArchived(offset)
  const restore = useRestore()
  const data = list.data

  function send(row: ArchivedRow) {
    setNote('')
    restore.mutate([{ event_id: row.event_id, archive_id: row.archive_id as number }], {
      onSuccess: (out) => {
        const id = row.event_id
        setNote(t(out.restored.includes(id) ? 'archive.restored' : 'archive.restore_refused', { id }))
        if (data?.rows.length === 1) setOffset(0)
      },
    })
  }

  return (
    <div className="archive">
      <Header title={t('archive.list_title')} sub={t('archive.list_sub')} />
      <p className="archive-status" role="status">{note}</p>
      {restore.error && <p role="alert" className="archive-alert">{t(describeError(restore.error))}</p>}
      {data ? (
        <>
          {data.rows.length === 0 && <p className="archive-empty">{t('archive.list_none')}</p>}
          <ul className="archive-list">
            {data.rows.map((row) => (
              <li key={row.event_id} className="archive-item">
                <Photo className="archive-item__photo" alt="" lazy src={`/api/frames/${row.thumb_frame_id}/thumb`} />
                <div className="archive-item__text">
                  <h2 className="archive-item__name">{t('archive.event', { id: row.event_id })}</h2>
                  <p className="archive__small">{placeAndTime(row)}</p>
                  <p className="archive__small">{how(row)}</p>
                </div>
                {row.can_restore && row.archive_id !== null ? (
                  <button type="button" className="archive-link" disabled={restore.isPending} onClick={() => send(row)}
                    aria-label={t('archive.restore_label', { id: row.event_id })}>{t('archive.restore')}</button>
                ) : (
                  <span className="archive__small">
                    {t(row.manual ? 'archive.read_only' : 'archive.restore_officer')}
                  </span>
                )}
              </li>
            ))}
          </ul>
          <Pager offset={offset} total={data.total} onGo={setOffset} />
        </>
      ) : list.isError ? <LoadError onRetry={() => void list.refetch()} /> : <Loading />}
    </div>
  )
}
