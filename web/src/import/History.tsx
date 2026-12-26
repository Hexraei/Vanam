import { Link } from 'react-router-dom'
import { t, tCount } from '../i18n'
import { formatDay, formatNumber } from '../home/format'
import { useBatches, type BatchRow } from './data'

const STATUS_KEY = {
  none: 'import.status_none', running: 'import.status_running', complete: 'import.status_complete',
  partial: 'import.status_partial', interrupted: 'import.status_interrupted', failed: 'import.status_failed',
} as const

export function secondCopyText(c: { verified: number; total: number }): string {
  return c.verified > 0
    ? t('import.second_verified', { verified: formatNumber(c.verified), total: formatNumber(c.total) })
    : t('import.no_second_copy')
}

function Row({ b }: { b: BatchRow }) {
  return (
    <li className="import-batch">
      <div className="import-batch__top">
        <span className={`import-chip import-chip--${b.status}`}>{t(STATUS_KEY[b.status])}</span>
        <span>{formatDay(b.started_at) ?? t('import.history_date_unknown')}</span>
        <span>{b.camera ? t('import.history_camera', { camera: b.camera }) : t('import.history_camera_none')}</span>
        {b.needs_acknowledgement && <strong>{t('import.needs_ack')}</strong>}
        <Link className="import-link" to={`/import/batches/${b.id}`}
          aria-label={t('import.history_open_label', { when: formatDay(b.started_at) ?? t('import.history_date_unknown') })}>
          {t('import.history_open')}
        </Link>
      </div>
      <p className="import-batch__meta">
        {tCount('import.history_files', b.total, { done: formatNumber(b.done), n: formatNumber(b.total) })}
        {' · '}{secondCopyText(b.second_copy)}
        {b.label ? ` · ${b.label}` : ''}
      </p>
    </li>
  )
}

export function History() {
  const { data, isPending, isError } = useBatches()
  return (
    <section className="import-card" aria-labelledby="import-history-title">
      <h2 className="import-card__title" id="import-history-title">{t('import.history_title')}</h2>
      {isPending && <p role="status" className="t-small">{t('import.history_loading')}</p>}
      {isError && <p role="alert" className="import-error">{t('import.history_error')}</p>}
      {data && data.items.length === 0 && <p className="t-body">{t('import.history_empty')}</p>}
      {data && data.items.length > 0 && (
        <ul className="import-history">{data.items.map((b) => <Row key={b.id} b={b} />)}</ul>
      )}
      {data?.has_more && <p className="t-small">{t('import.history_more')}</p>}
    </section>
  )
}
