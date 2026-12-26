import { useState, type FormEvent, type ReactNode } from 'react'
import type { ImportJob } from '../api/types'
import { useSession } from '../auth/SessionProvider'
import { t, type CopyKey } from '../i18n'
import { Counts } from './Counts'
import {
  canAcknowledge, describeApiError, describeFailure, headlineFor, needsAcknowledgement, useAcknowledge,
} from './data'
import { FileSentence } from './FileSentence'
import { ProblemList } from './ProblemList'
import { RetryCard } from './RetryCard'
import { SecondCopyLine } from './SecondCopyLine'
import { StepRows } from './StepRows'
import { useHeadingFocus } from './useHeadingFocus'
import './import.css'

const baseName = (relpath: string) => relpath.split(/[\\/]/).pop() || relpath

function titleOf(job: ImportJob): { title: ReactNode; body: CopyKey | null } {
  if (job.state === 'failed') return { title: t('import.failed_title'), body: describeFailure(job) }
  if (job.state === 'cancelled') return { title: t('import.interrupted_title'), body: 'import.fail_stopped' }
  const first = job.problems[0]
  if (first) return { title: <FileSentence k={headlineFor(first.state, first.error)} file={baseName(first.file)} />, body: null }
  return { title: t('import.headline_none'), body: null }
}

/** An import that failed, or finished without some of its files. */
export function AttentionView({ job, onClose, onStarted }: {
  job: ImportJob; onClose(): void; onStarted(job: ImportJob): void
}) {
  const { user } = useSession()
  const heading = useHeadingFocus<HTMLHeadingElement>()
  const ack = useAcknowledge()
  const [reason, setReason] = useState('')
  const { title, body } = titleOf(job)

  function acknowledge(ev: FormEvent) {
    ev.preventDefault()
    const r = reason.trim()
    if (r === '' || job.batch_id === null || ack.isPending) return
    ack.mutate({ batchId: job.batch_id, reason: r })
  }

  return (
    <div className="import">
      <h1 className="t-page-title import__heading" tabIndex={-1} ref={heading}>{title}</h1>
      {body && <p className="import__sub">{t(body)}</p>}

      {job.summary && <Counts summary={job.summary} />}
      {job.state !== 'done' && <StepRows job={job} />}
      {job.batch_id !== null && <SecondCopyLine copy={job.second_copy} />}
      <ProblemList job={job} />
      <RetryCard job={job} onStarted={onStarted} />

      {canAcknowledge(user.role) && needsAcknowledgement(job) && job.batch_id !== null && !ack.isSuccess && (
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
      {ack.error && <p role="alert" className="import-error">{t(describeApiError(ack.error))}</p>}

      <div className="import-actions">
        <span />
        <button type="button" className="btn btn-secondary" onClick={onClose}>{t('import.close')}</button>
      </div>
    </div>
  )
}
