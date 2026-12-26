import { useRef, useState, type FormEvent, type ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { FileSentence } from './FileSentence'
import { formatNumber } from '../home/format'
import { t, type CopyKey } from '../i18n'
import {
  describeApiError, describeFailure, headlineFor, isAcknowledged, rememberBackup, rememberedBackup, stateLabel, useAcknowledge,
  useStartImport, type ImportOptions, type ImportStatus, type StartOut,
} from './data'
import { ProblemList } from './ProblemList'
import { SecondCopyLine } from './SecondCopyLine'
import { useHeadingFocus } from './useHeadingFocus'
import './import.css'

const baseName = (relpath: string) => relpath.split(/[\\/]/).pop() || relpath

function titleOf(status: ImportStatus): { title: ReactNode; body: CopyKey | null } {
  if (status.status === 'interrupted') {
    return {
      title: t('import.interrupted_title'),
      body: status.last_error_code ? describeFailure(status.last_error_code) : 'import.interrupted_body',
    }
  }
  const first = status.problems[0]
  if (status.status === 'failed' && !first) {
    return { title: t('import.failed_title'), body: describeFailure(status.last_error_code) }
  }
  if (first) return { title: <FileSentence k={headlineFor(first.state, first.code)} file={baseName(first.relpath)} />, body: null }
  return { title: t('import.headline_none'), body: null }
}

export function AttentionView({ status, options, onClose, canRetry = true, onStarted }: {
  status: ImportStatus; options: ImportOptions; onClose(): void
  /** False when another task is running: Retry would be refused. */
  canRetry?: boolean
  onStarted?(out: StartOut): void
}) {
  const queryClient = useQueryClient()
  const [pick, setPick] = useState('')
  const heading = useHeadingFocus<HTMLHeadingElement>()
  const start = useStartImport()
  const ack = useAcknowledge()
  const [reason, setReason] = useState('')
  const sending = useRef(false)
  const { title, body } = titleOf(status)

  const sourceId = status.source_id ?? null
  // The camera travels only when this result's card is the one listed now under the same id; when unsure,
  // none is sent and the server decides (or asks).
  const sameCard = sourceId !== null && options.sources.some((s) => s.id === sourceId)
  const acknowledged = isAcknowledged(status)

  // The second copy chosen at Start is kept per batch; when this tab never saw it and one was
  // asked for, ask again instead of dropping it.
  const sc = status.second_copy
  const remembered = rememberedBackup(queryClient, status.batch_id)
  const asked = (sc.skipped_reason !== null && sc.skipped_reason !== 'not_requested') || (sc.total > 0 && sc.verified < sc.total)
  const needsPick = remembered === undefined && asked
  const backupId = remembered !== undefined ? remembered : needsPick && pick !== '' ? pick : null

  function retry() {
    if (sourceId === null || sending.current || !canRetry) return
    sending.current = true
    start.mutate({ source_id: sourceId, camera: sameCard ? status.camera : null, label: null, backup_id: backupId }, {
      onSuccess: (out) => {
        rememberBackup(queryClient, out.batch_id ?? status.batch_id, backupId)
        onStarted?.(out)
      },
      onSettled: () => { sending.current = false },
    })
  }
  function acknowledge(ev: FormEvent) {
    ev.preventDefault()
    const r = reason.trim()
    if (r === '' || status.batch_id === null || ack.isPending) return
    ack.mutate({ batchId: status.batch_id, reason: r })
  }

  const counts = Object.entries(status.counts_by_state).filter(([, n]) => n > 0)
  const error = start.error ?? ack.error
  return (
    <div className="import">
      <h1 className="t-page-title import__heading" tabIndex={-1} ref={heading}>{title}</h1>
      {body && <p className="import__sub">{t(body)}</p>}

      {counts.length > 0 && (
        <section className="import-card" aria-labelledby="import-counts-title">
          <h2 className="import-card__title" id="import-counts-title">{t('import.counts_title')}</h2>
          <ul className="import-counts">
            {counts.map(([state, n]) => <li key={state}>{t(stateLabel(state))}: {formatNumber(n)}</li>)}
          </ul>
        </section>
      )}

      <SecondCopyLine copy={sc} />

      <ProblemList status={status} />

      {options.can_start && (
        <section className="import-card">
          <p className="t-small">{t(acknowledged ? 'import.retry_hint_new' : 'import.retry_hint')}</p>
          {sourceId === null && <p className="t-small">{t('import.retry_need_card')}</p>}
          {!canRetry && <p className="t-small">{t('import.retry_busy')}</p>}
          {needsPick && (
            <div className="import-field">
              <label className="import-field__label" htmlFor="import-retry-backup">{t('import.backup_pick')}</label>
              <select id="import-retry-backup" className="import-input" value={pick}
                aria-describedby="import-retry-backup-hint" onChange={(e) => setPick(e.target.value)}>
                <option value="">{t('import.backup_none')}</option>
                {options.backup_targets.map((b) => <option key={b.id} value={b.id}>{b.label} ({b.display_path})</option>)}
              </select>
              <span className="import-field__hint" id="import-retry-backup-hint">{t('import.second_pick_again')}</span>
            </div>
          )}
          <div>
            <button type="button" className="btn btn-primary" onClick={retry}
              disabled={sourceId === null || !canRetry || start.isPending}>
              {start.isPending ? t('import.retrying') : t('import.retry')}
            </button>
          </div>
        </section>
      )}

      {options.can_acknowledge && status.needs_acknowledgement && status.batch_id !== null && (
        <form className="import-card import-form" onSubmit={acknowledge} aria-label={t('import.ack_title')}>
          <h2 className="import-card__title">{t('import.ack_title')}</h2>
          <p className="t-small">{t('import.ack_help')}</p>
          <div className="import-field">
            <label className="import-field__label" htmlFor="import-ack-reason">{t('import.ack_reason')}</label>
            <textarea id="import-ack-reason" className="import-input" required maxLength={500} value={reason}
              aria-describedby="import-ack-hint" onChange={(e) => setReason(e.target.value)} />
            <span className="import-field__hint" id="import-ack-hint">{t('import.ack_reason_hint')}</span>
          </div>
          <div>
            <button type="submit" className="btn btn-secondary" disabled={reason.trim() === '' || ack.isPending}>
              {t('import.ack_button')}
            </button>
          </div>
        </form>
      )}
      {ack.isSuccess && <p role="status" className="t-body">{t('import.ack_done')}</p>}

      {error && <p role="alert" className="import-error">{t(describeApiError(error))}</p>}
      <div className="import-actions">
        <span />
        <button type="button" className="btn btn-secondary" onClick={onClose}>{t('import.close')}</button>
      </div>
    </div>
  )
}
