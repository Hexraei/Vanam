import { Link } from 'react-router-dom'
import type { ImportJob } from '../api/types'
import { t, tCount } from '../i18n'
import { formatDay, formatNumber, toLocal } from '../home/format'
import { OUTCOME_KEY, needsAcknowledgement, outcomeOf, useJobs } from './data'
import { secondCopyText } from './SecondCopyLine'

function Row({ job }: { job: ImportJob }) {
  const outcome = outcomeOf(job)
  const when = formatDay(toLocal(job.created_at)) ?? t('import.history_date_unknown')
  return (
    <li className="import-batch">
      <div className="import-batch__top">
        <span className={`import-chip import-chip--${outcome}`}>{t(OUTCOME_KEY[outcome])}</span>
        <span>{when}</span>
        <span>{job.camera ? t('import.history_camera', { camera: job.camera }) : t('import.history_camera_none')}</span>
        {needsAcknowledgement(job) && <strong>{t('import.needs_ack')}</strong>}
        <Link className="import-link" to={`/import/jobs/${job.id}`}
          aria-label={t('import.history_open_label', { when })}>
          {t('import.history_open')}
        </Link>
      </div>
      <p className="import-batch__meta">
        {job.summary && <>{tCount('import.history_files', job.summary.copied, { n: formatNumber(job.summary.copied) })}{' · '}</>}
        {secondCopyText(job.second_copy)}
        {job.label && <> · <bdi>{job.label}</bdi></>}
      </p>
    </li>
  )
}

export function History() {
  const { data, isPending, isError } = useJobs()
  return (
    <section className="import-card" aria-labelledby="import-history-title">
      <h2 className="import-card__title" id="import-history-title">{t('import.history_title')}</h2>
      {isPending && <p role="status" className="t-small">{t('import.history_loading')}</p>}
      {isError && <p role="alert" className="import-error">{t('import.history_error')}</p>}
      {data && data.length === 0 && <p className="t-body">{t('import.history_empty')}</p>}
      {data && data.length > 0 && (
        <ul className="import-history">{data.map((j) => <Row key={j.id} job={j} />)}</ul>
      )}
      {data && <p className="t-small">{t('import.history_scope')}</p>}
    </section>
  )
}
