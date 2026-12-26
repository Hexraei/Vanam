import { Link, useNavigate } from 'react-router-dom'
import type { CamtrapSummary } from '../api/types'
import { formatNumber } from '../home/format'
import { t, tCount, type CopyKey, type PluralKey } from '../i18n'
import { PackageDrawing } from './Art'
import { useGenerate, usePreview } from './data'
import { Checklist, Head, Problem, Validation } from './parts'

const TABLES: ReadonlyArray<readonly [string, CopyKey, keyof CamtrapSummary['tables'], PluralKey]> = [
  ['deployments.csv', 'reports.deployments_hint', 'deployments', 'reports.n_deployments'],
  ['media.csv', 'reports.media_hint', 'media', 'reports.n_media'],
  ['observations.csv', 'reports.observations_hint', 'observations', 'reports.n_observations'],
]

export function CamtrapPreview() {
  const preview = usePreview('camtrap')
  const generate = useGenerate()
  const navigate = useNavigate()
  const summary = preview.data?.kind === 'camtrap' ? preview.data : null
  return (
    <div className="reports">
      <Head title="reports.camtrap_title" sub={t('reports.camtrap_sub')} back="/reports" />
      {preview.isPending && <p role="status">{t('reports.preview_loading')}</p>}
      {preview.isError && <Problem error={preview.error} onRetry={() => void preview.refetch()} />}
      {summary && (
        <>
          <div className="reports-package">
            <ul className="reports-parts">
              <li>
                <span><span>{'datapackage.json'}</span><small>{t('reports.datapackage_hint')}</small></span>
                <span>{t('reports.one_project')}</span>
              </li>
              {TABLES.map(([file, hint, table, plural]) => (
                <li key={file}>
                  <span><span>{file}</span><small>{t(hint)}</small></span>
                  <span>{tCount(plural, summary.tables[table], { n: formatNumber(summary.tables[table]) })}</span>
                </li>
              ))}
              <li>
                <span><span>{t('reports.checks')}</span><small>{t('reports.checks_hint')}</small></span>
                <span className={summary.valid ? 'reports-parts__ok' : 'reports-parts__bad'}>
                  {t(summary.valid ? 'reports.checks_passed' : 'reports.not_valid')}
                </span>
              </li>
            </ul>
            <PackageDrawing />
          </div>
          <Validation errors={summary.validation_errors} />
          <Checklist items={summary.checklist} />
          {generate.isError && <Problem error={generate.error} />}
          <div className="reports-actions">
            <Link className="reports-link" to="/reports">{t('reports.back_to_report')}</Link>
            <button type="button" className="btn reports-primary" disabled={generate.isPending}
              onClick={() => generate.mutate('camtrap', {
                onSuccess: (made) => navigate(`/reports/saved/${made.id}`, { state: { made: true } }),
              })}>
              {generate.isPending ? t('reports.creating') : t('reports.create_package')}
            </button>
          </div>
        </>
      )}
    </div>
  )
}
