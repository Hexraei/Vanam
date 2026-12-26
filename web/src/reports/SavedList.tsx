import { Link } from 'react-router-dom'
import type { ReportListItem } from '../api/types'
import { formatStamp, formatDay, formatNumber, toLocal } from '../home/format'
import { t, tCount } from '../i18n'
import { useReports } from './data'
import { Problem } from './parts'

function Item({ report }: { report: ReportListItem }) {
  const local = toLocal(report.created_at)
  const when = formatStamp(local) ?? t('reports.date_unknown')
  const kind = t(report.kind === 'range' ? 'reports.kind_range' : 'reports.kind_camtrap')
  return (
    <li className="reports-saved__item">
      <span>
        <span className="reports-saved__kind">{kind}</span>
        <span className="reports-saved__meta">
          <time dateTime={report.created_at} title={formatDay(local) ?? undefined}>{when}</time>
          {' · '}<bdi>{t('reports.made_by', { name: report.by })}</bdi>
          {report.checklist_count > 0 && <> · {tCount('reports.checklist_count', report.checklist_count,
            { n: formatNumber(report.checklist_count) })}</>}
          {!report.valid && <> · <strong>{t('reports.not_valid')}</strong></>}
        </span>
      </span>
      <Link className="reports-link" to={`/reports/saved/${report.id}`}
        aria-label={t('reports.open_label', { kind, when })}>{t('reports.open')}</Link>
    </li>
  )
}

export function SavedList() {
  const { data, isPending, isError, error, refetch } = useReports()
  return (
    <section className="reports-card" aria-labelledby="reports-saved-title">
      <h2 className="reports-card__title" id="reports-saved-title">{t('reports.saved_title')}</h2>
      {isPending && <p role="status">{t('reports.saved_loading')}</p>}
      {isError && <Problem error={error} onRetry={() => void refetch()} />}
      {data?.length === 0 && <p>{t('reports.saved_empty')}</p>}
      {data && data.length > 0 && (
        <ul className="reports-saved">{data.map((r) => <Item key={r.id} report={r} />)}</ul>
      )}
      <p className="reports-note">{t('reports.saved_scope')}</p>
    </section>
  )
}
