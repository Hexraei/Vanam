import { Link, useLocation } from 'react-router-dom'
import type { CamtrapSummary, RangeSummary, SavedReport as Saved } from '../api/types'
import { folderDownload } from '../assets/manifest'
import { formatDay, formatNumber, formatStamp, toLocal } from '../home/format'
import { t, tCount } from '../i18n'
import { Crossing } from './Art'
import { LABEL_SECTION, isReportId, labelsIn, useReport } from './data'
import { Checklist, Files, Head, Problem, Validation } from './parts'
import { RangeBody } from './RangePreview'

/** Lines that fit on the drawn sheet; the full list follows below it. */
const SHEET_ROWS = 6
type Of<S> = Saved & S

function Range({ report }: { report: Of<RangeSummary> }) {
  const labels = report.rows.filter((r) => r.section === LABEL_SECTION)
  const facts = [
    ['reports.total_labels', labelsIn(report.rows).length],
    ['reports.total_archived', report.archived],
    ['reports.total_restored', report.restored],
  ] as const
  return (
    <>
      <div className="reports-document">
        <div className="reports-sheet" aria-hidden="true">
          <div className="reports-sheet__top">
            <span className="reports-sheet__brand">{t('app.name')}</span>
            <span>{formatDay(toLocal(report.created_at)) ?? ''}</span>
          </div>
          <p className="reports-sheet__title">{t('reports.range_title')}</p>
          <ul>
            {labels.slice(0, SHEET_ROWS).map((r) => (
              <li key={[r.camera, r.label, r.source].join('|')}>
                <span><bdi>{r.label}</bdi><small>{t('reports.camera', { camera: r.camera })}</small></span>
                <span>{formatNumber(r.count)}</span>
              </li>
            ))}
          </ul>
          {labels.length > SHEET_ROWS && (
            <p className="reports-sheet__more">{t('reports.sheet_more', { n: formatNumber(labels.length - SHEET_ROWS) })}</p>
          )}
          <p className="reports-sheet__foot">{t('reports.sheet_foot')}</p>
        </div>
        <div className="reports-facts">
          <h2 className="reports-facts__name">{report.id}</h2>
          <p className="reports-sub">{t('reports.folder', { id: report.id })}</p>
          <dl>
            {facts.map(([key, n]) => <div key={key}><dt>{t(key)}</dt><dd>{formatNumber(n)}</dd></div>)}
          </dl>
          <Files id={report.id} files={report.files} />
        </div>
      </div>
      <RangeBody summary={report} />
      <div className="reports-actions reports-actions--end">
        <Link className="btn reports-primary" to="/reports/camtrap">{t('reports.export_camtrap')}</Link>
      </div>
    </>
  )
}

function Camtrap({ report }: { report: Of<CamtrapSummary> }) {
  const { media } = report.tables
  return (
    <>
      <section className="reports-ready" aria-labelledby="reports-ready-name">
        <div>
          <img src={folderDownload} alt="" />
          <h2 className="reports-ready__name" id="reports-ready-name">{report.id}</h2>
          <p className="reports-files__size">
            {tCount('reports.n_files', report.files.length, { n: formatNumber(report.files.length) })}
            {' / '}{tCount('reports.n_media', media, { n: formatNumber(media) })}
          </p>
          <p className="reports-files__size">{t('reports.folder', { id: report.id })}</p>
        </div>
        <Crossing large />
      </section>
      <Files id={report.id} files={report.files} />
      <Validation errors={report.validation_errors} />
      <Checklist items={report.checklist} />
      <div className="reports-actions">
        <Link className="reports-link" to="/import">{t('reports.import_another')}</Link>
        <Link className="btn reports-primary" to="/model-checks">{t('reports.model_checks')}</Link>
      </div>
    </>
  )
}

function Loaded({ id }: { id: string }) {
  const report = useReport(id)
  const { state } = useLocation() as { state: { made?: boolean } | null }
  const data = report.data
  if (!data) {
    return (
      <div className="reports">
        <Head title="nav.reports" back="/reports" />
        {report.isError ? <Problem error={report.error} onRetry={() => void report.refetch()} />
          : <p role="status">{t('reports.loading')}</p>}
      </div>
    )
  }
  const when = formatStamp(toLocal(data.created_at)) ?? t('reports.date_unknown')
  return (
    <div className="reports">
      <Head title={data.kind === 'range' ? 'reports.range_ready' : 'reports.camtrap_ready'}
        sub={t('reports.saved_sub', { when, name: data.by })} back="/reports" focus={state?.made === true} />
      {data.kind === 'range' ? <Range report={data} /> : <Camtrap report={data} />}
    </div>
  )
}

export function SavedReport({ id }: { id: string | undefined }) {
  if (isReportId(id)) return <Loaded key={id} id={id} />
  return (
    <div className="reports">
      <Head title="nav.reports" back="/reports" />
      <p role="alert" className="reports-error">{t('reports.err_not_found')}</p>
    </div>
  )
}
