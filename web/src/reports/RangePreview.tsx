import { Link, useNavigate } from 'react-router-dom'
import type { RangeSummary } from '../api/types'
import { formatNumber } from '../home/format'
import { t, type CopyKey } from '../i18n'
import { Crossing } from './Art'
import { eventsIn, labelsIn, useGenerate, usePreview } from './data'
import { Checklist, Counts, Head, Problem } from './parts'
import { SavedList } from './SavedList'

export function totalsOf(s: RangeSummary): Array<[CopyKey, number]> {
  return [
    ['reports.total_empty', eventsIn(s.rows, 'events marked empty')],
    ['reports.total_time_unknown', eventsIn(s.rows, 'time-unknown events')],
    ['reports.total_labels', labelsIn(s.rows).length],
    ['reports.total_archived', s.archived],
    ['reports.total_restored', s.restored],
  ]
}

function Models({ models }: { models: RangeSummary['models'] }) {
  return (
    <section className="reports-card" aria-labelledby="reports-models-title">
      <h2 className="reports-card__title" id="reports-models-title">{t('reports.models_title')}</h2>
      <ul className="reports-checklist">
        {models.map((m) => (
          <li key={m.run}>
            {t('reports.model_run', { run: m.run })} <bdi>{m.models}</bdi>
            {m.mock && <> <strong>{t('reports.model_mock')}</strong></>}
          </li>
        ))}
      </ul>
    </section>
  )
}

/** Everything a range report says; used for the preview and for a saved one. */
export function RangeBody({ summary }: { summary: RangeSummary }) {
  return (
    <>
      <Counts rows={summary.rows} gapSeconds={summary.gap_seconds} />
      <Checklist items={summary.checklist} />
      <Models models={summary.models} />
    </>
  )
}

export function RangePreview() {
  const preview = usePreview('range')
  const generate = useGenerate()
  const navigate = useNavigate()
  const summary = preview.data?.kind === 'range' ? preview.data : null
  return (
    <div className="reports">
      <Head title="reports.range_title" sub={t('reports.range_sub')}><Crossing /></Head>
      <p className="reports-note">{t('reports.period_note')}</p>
      {preview.isPending && <p role="status">{t('reports.preview_loading')}</p>}
      {preview.isError && <Problem error={preview.error} onRetry={() => void preview.refetch()} />}
      {summary && (
        <>
          <dl className="reports-totals">
            {totalsOf(summary).map(([key, n]) => (
              <div key={key}><dt>{t(key)}</dt><dd>{formatNumber(n)}</dd></div>
            ))}
          </dl>
          <RangeBody summary={summary} />
          {generate.isError && <Problem error={generate.error} />}
          <div className="reports-actions">
            <button type="button" className="reports-link" disabled={generate.isPending}
              onClick={() => generate.mutate('range', {
                onSuccess: (made) => navigate(`/reports/saved/${made.id}`, { state: { made: true } }),
              })}>
              {generate.isPending ? t('reports.saving') : t('reports.save_range')}
            </button>
            <Link className="btn reports-primary" to="/reports/camtrap">{t('reports.export_camtrap')}</Link>
          </div>
        </>
      )}
      <SavedList />
    </div>
  )
}
