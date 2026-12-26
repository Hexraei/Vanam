import { useState, type ReactNode } from 'react'
import { FileSentence } from './FileSentence'
import { formatNumber, formatStamp } from '../home/format'
import { t, tCount } from '../i18n'
import { describeApiError, useBackup, useRecheck, type ImportOptions, type ImportStatus } from './data'
import { ProblemList } from './ProblemList'
import { SecondCopyLine } from './SecondCopyLine'
import { useHeadingFocus } from './useHeadingFocus'
import './import.css'

/** The only place that may claim every copy matches. */
export function everyCopyMatches(s: ImportStatus): boolean {
  if (s.status !== 'complete' || s.problems_total !== 0 || s.problems.length > 0 || s.empty) return false
  if ((s.recheck?.problems ?? 0) !== 0) return false
  // Any state other than copied-and-checked or already-in-the-project is a problem-ish state.
  const odd = Object.entries(s.counts_by_state).some(([k, n]) => n > 0 && k !== 'copied_verified' && k !== 'duplicate')
  if (odd) return false
  // A duplicate's stored original was only compared by size at import time: claim a match only after a re-check.
  return (s.counts_by_state.duplicate ?? 0) === 0 || s.recheck !== null
}
/** True when nothing is wrong that we know of, but the title cannot claim a match yet. */
const unconfirmed = (s: ImportStatus): boolean =>
  s.status === 'complete' && s.problems_total === 0 && s.problems.length === 0 && !s.empty
  && (s.recheck?.problems ?? 0) === 0
  && !Object.entries(s.counts_by_state).some(([k, n]) => n > 0 && k !== 'copied_verified' && k !== 'duplicate')

export function VerifiedView({ status, options, onAnother }: {
  status: ImportStatus; options: ImportOptions; onAnother(): void
}) {
  const heading = useHeadingFocus<HTMLHeadingElement>()
  const recheck = useRecheck()
  const backup = useBackup()
  const [target, setTarget] = useState('')
  const matches = everyCopyMatches(status)
  const title = status.empty ? t('import.empty_title') : matches ? t('import.verified_title') : unconfirmed(status) ? t('import.done_title') : t('import.notes_title')
  const tq = status.time_quality.counts
  const items: ReactNode[] = [
    ...status.cross_camera.map((c) => (
      <FileSentence k="import.item_cross_camera" file={c.relpath} vars={{ camera: c.camera }} />)),
  ]
  if ((tq.fs_fallback ?? 0) > 0) {
    items.push(tCount('import.item_time_fallback', tq.fs_fallback ?? 0, { n: formatNumber(tq.fs_fallback ?? 0) }))
  }
  if ((tq.unknown ?? 0) > 0) {
    items.push(tCount('import.item_time_unknown', tq.unknown ?? 0, { n: formatNumber(tq.unknown ?? 0) }))
  }
  const dup = status.counts_by_state.duplicate ?? 0
  const copied = status.counts_by_state.copied_verified ?? Math.max(0, status.done - dup)
  const body = dup > 0
    ? tCount('import.verified_body_dup', copied, { n: formatNumber(copied), dup: formatNumber(dup) })
    : tCount('import.verified_body', status.done, { n: formatNumber(status.done) })
  const sc = status.second_copy
  const canWrite = options.can_start && status.batch_id !== null && !status.empty
  const needsSecond = sc.total === 0 || sc.verified < sc.total
  const error = recheck.error ?? backup.error
  const r = status.recheck

  return (
    <div className="import">
      <h1 className="t-page-title import__heading" tabIndex={-1} ref={heading}>{title}</h1>
      {status.empty
        ? <p className="import__sub">{t('import.empty_body')}</p>
        : <p className="import__sub">{body}</p>}

      {!status.empty && <SecondCopyLine copy={sc} />}

      {items.length > 0 && (
        <section className="import-card import-card--warn" aria-labelledby="import-items-title">
          <h2 className="import-card__title" id="import-items-title">{t('import.items_title')}</h2>
          <ul>{items.map((x, i) => <li key={i}>{x}</li>)}</ul>
        </section>
      )}

      <ProblemList status={status} />

      {r && (
        <p className="t-body" role="status">
          {r.problems === 0
            ? t('import.recheck_result_none', { checked: formatNumber(r.checked), at: formatStamp(r.at) ?? r.at })
            : t('import.recheck_result_problems', {
              checked: formatNumber(r.checked), problems: formatNumber(r.problems), at: formatStamp(r.at) ?? r.at,
            })}
        </p>
      )}

      {canWrite && needsSecond && options.backup_targets.length > 0 && (
        <section className="import-card">
          <div className="import-field">
            <label className="import-field__label" htmlFor="import-backup-later">{t('import.backup_pick')}</label>
            <select id="import-backup-later" className="import-input" value={target}
              onChange={(e) => setTarget(e.target.value)}>
              <option value="">{t('import.backup_none')}</option>
              {options.backup_targets.map((b) => <option key={b.id} value={b.id}>{b.label} ({b.display_path})</option>)}
            </select>
          </div>
          <div>
            <button type="button" className="btn btn-secondary" disabled={target === '' || backup.isPending}
              onClick={() => status.batch_id !== null && backup.mutate({ batchId: status.batch_id, backupId: target })}>
              {backup.isPending ? t('import.backup_making') : t('import.backup_make')}
            </button>
          </div>
        </section>
      )}

      {error && <p role="alert" className="import-error">{t(describeApiError(error))}</p>}
      <div className="import-actions">
        <span />
        <div className="import-actions__group">
          {canWrite && (
            <button type="button" className="btn btn-secondary" disabled={recheck.isPending}
              onClick={() => status.batch_id !== null && recheck.mutate(status.batch_id)}>
              {recheck.isPending ? t('import.rechecking') : t('import.recheck_button')}
            </button>
          )}
          <button type="button" className="btn btn-primary" onClick={onAnother}>{t('import.another')}</button>
        </div>
      </div>
    </div>
  )
}
