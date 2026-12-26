import { useState } from 'react'
import type { ImportJob } from '../api/types'
import { formatNumber, formatStamp, toLocal } from '../home/format'
import { t, tCount } from '../i18n'
import { Counts } from './Counts'
import {
  describeApiError, isEmptyImport, outcomeOf, problemsTotal, useBackup, useBackupTargets, useRecheck,
} from './data'
import { ProblemList } from './ProblemList'
import { RetryCard } from './RetryCard'
import { SecondCopyLine } from './SecondCopyLine'
import { useHeadingFocus } from './useHeadingFocus'
import './import.css'

/** Nothing is wrong that we know of. */
const isClean = (j: ImportJob): boolean =>
  outcomeOf(j) === 'complete' && !isEmptyImport(j) && problemsTotal(j) === 0 && (j.recheck?.problems ?? 0) === 0

/**
 * The only place that may claim every copy matches. Files that were already in the project were not
 * copied now, so with any of those the claim waits for a clean re-check.
 */
export const everyCopyMatches = (j: ImportJob): boolean =>
  isClean(j) && (j.summary?.already_had === 0 || Boolean(j.recheck))

export function VerifiedView({ job, onAnother, onStarted }: {
  job: ImportJob; onAnother(): void; onStarted(job: ImportJob): void
}) {
  const heading = useHeadingFocus<HTMLHeadingElement>()
  const recheck = useRecheck()
  const backup = useBackup()
  const [target, setTarget] = useState('')
  const empty = isEmptyImport(job)
  const title = empty ? 'import.empty_title' : everyCopyMatches(job) ? 'import.verified_title'
    : isClean(job) ? 'import.done_title' : 'import.notes_title'
  const copied = job.summary?.copied ?? 0
  const dup = job.summary?.already_had ?? 0
  const body = dup > 0
    ? tCount('import.verified_body_dup', copied, { n: formatNumber(copied), dup: formatNumber(dup) })
    : tCount('import.verified_body', copied, { n: formatNumber(copied) })
  const sc = job.second_copy
  const batchId = empty ? null : job.batch_id
  const needsSecond = !sc || sc.total === 0 || sc.verified < sc.total
  const targets = useBackupTargets(batchId !== null && needsSecond).data ?? []
  const error = recheck.error ?? backup.error
  const r = job.recheck
  const busy = Boolean(job.activity)

  return (
    <div className="import">
      <h1 className="t-page-title import__heading" tabIndex={-1} ref={heading}>{t(title)}</h1>
      <p className="import__sub">{empty ? t('import.empty_body') : body}</p>
      {!empty && <SecondCopyLine copy={sc} />}
      {job.summary && <Counts summary={job.summary} />}
      <ProblemList job={job} />
      <RetryCard job={job} onStarted={onStarted} />

      {job.activity && (
        <p className="t-body" role="status">
          {t(job.activity === 'recheck' ? 'import.recheck_running' : 'import.backup_running')}
        </p>
      )}
      {r && !busy && (
        <p className="t-body" role="status">
          {r.problems === 0
            ? t('import.recheck_result_none', { checked: formatNumber(r.checked), at: formatStamp(toLocal(r.at)) ?? r.at })
            : t('import.recheck_result_problems', {
              checked: formatNumber(r.checked), problems: formatNumber(r.problems), at: formatStamp(toLocal(r.at)) ?? r.at,
            })}
        </p>
      )}

      {batchId !== null && needsSecond && targets.length > 0 && (
        <section className="import-card">
          <div className="import-field">
            <label className="import-field__label" htmlFor="import-backup-later">{t('import.backup_pick')}</label>
            <select id="import-backup-later" className="import-input" value={target}
              onChange={(e) => setTarget(e.target.value)}>
              <option value="">{t('import.backup_none')}</option>
              {targets.map((b) => <option key={b.id} value={b.id}>{b.label} ({b.display_path})</option>)}
            </select>
          </div>
          <div>
            <button type="button" className="btn btn-secondary" disabled={target === '' || backup.isPending || busy}
              onClick={() => backup.mutate({ batchId, backupId: target })}>
              {backup.isPending ? t('import.backup_making') : t('import.backup_make')}
            </button>
          </div>
        </section>
      )}

      {error && <p role="alert" className="import-error">{t(describeApiError(error))}</p>}
      <div className="import-actions">
        <span />
        <div className="import-actions__group">
          {batchId !== null && (
            <button type="button" className="btn btn-secondary" disabled={recheck.isPending || busy}
              onClick={() => recheck.mutate(batchId)}>
              {recheck.isPending ? t('import.rechecking') : t('import.recheck_button')}
            </button>
          )}
          <button type="button" className="btn btn-primary" onClick={onAnother}>{t('import.another')}</button>
        </div>
      </div>
    </div>
  )
}
