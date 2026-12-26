import { useId, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import type { ReportFile, ReportRow } from '../api/types'
import { chevronBack } from '../assets/manifest'
import { formatNumber } from '../home/format'
import { t, tCount, type CopyKey } from '../i18n'
import { useHeadingFocus } from '../import/useHeadingFocus'
import { LABEL_SECTION, describeReportError, sectionKey, useDownload } from './data'

export function Head({ title, sub, back, focus = false, children }: {
  title: CopyKey; sub?: ReactNode; back?: string; focus?: boolean; children?: ReactNode
}) {
  const heading = useHeadingFocus<HTMLHeadingElement>(focus)
  return (
    <header className="reports-head">
      <div>
        {back && (
          <Link className="reports-back" to={back}>
            <span className="reports-back__icon"><img src={chevronBack} alt="" /></span>{t('reports.back')}
          </Link>
        )}
        <h1 className="reports-title" tabIndex={-1} ref={heading}>{t(title)}</h1>
        {sub && <p className="reports-sub">{sub}</p>}
      </div>
      {children}
    </header>
  )
}

/** Mock results are a state of the project, not a fault: they get the honesty banner and no retry. */
export function Problem({ error, onRetry }: { error: unknown; onRetry?(): void }) {
  const key = describeReportError(error)
  if (key === 'reports.err_mock') {
    return (
      <div className="reports-mock" role="status">
        <strong>{t('reports.mock_title')}</strong>
        <p>{t(key)}</p>
      </div>
    )
  }
  return (
    <p role="alert" className="reports-error">
      {t(key)}{' '}
      {onRetry && <button type="button" className="reports-link" onClick={onRetry}>{t('reports.try_again')}</button>}
    </p>
  )
}

const decidedBy = (source: string): string =>
  source === 'human' ? t('reports.source_human') : source === 'machine' ? t('reports.source_machine') : ''

function Rows({ caption, rows }: { caption: CopyKey; rows: ReportRow[] }) {
  return (
    <table className="reports-table">
      <caption>{t(caption)}</caption>
      <thead>
        <tr>
          <th scope="col">{t('reports.col_what')}</th>
          <th scope="col">{t('reports.col_source')}</th>
          <th scope="col" className="reports-num">{t('reports.col_events')}</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => {
          const key = r.section === LABEL_SECTION ? null : sectionKey(r)
          const name = key ? t(key) : r.section === LABEL_SECTION ? r.label : `${r.section} ${r.label}`
          return (
            <tr key={[r.camera, r.section, r.label, r.source].join('|')}>
              <th scope="row">
                <bdi className="reports-table__name">{name}</bdi>
                <span className="reports-table__camera">{t('reports.camera', { camera: r.camera })}</span>
              </th>
              <td className="reports-table__source">{decidedBy(r.source)}</td>
              <td className="reports-num">{formatNumber(r.count)}</td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}

export function Counts({ rows, gapSeconds }: { rows: ReportRow[]; gapSeconds: number }) {
  const labels = rows.filter((r) => r.section === LABEL_SECTION)
  const others = rows.filter((r) => r.section !== LABEL_SECTION)
  return (
    <>
      {rows.length === 0 && <p className="t-body">{t('reports.no_rows')}</p>}
      {labels.length > 0 && <Rows caption="reports.labels_title" rows={labels} />}
      {others.length > 0 && <Rows caption="reports.others_title" rows={others} />}
      <p className="reports-note">{t('reports.counts_note', { seconds: formatNumber(gapSeconds) })}</p>
    </>
  )
}

/** The server's own notes on missing or left-out data, word for word. */
export function Checklist({ items }: { items: string[] }) {
  const id = useId()
  return (
    <section className="reports-card" aria-labelledby={id}>
      <h2 className="reports-card__title" id={id}>{t('reports.checklist_title')}</h2>
      {items.length === 0 ? <p>{t('reports.checklist_empty')}</p> : (
        <ul className="reports-checklist">{items.map((c) => <li key={c}><bdi>{c}</bdi></li>)}</ul>
      )}
    </section>
  )
}

/** Spec errors come from the validator, word for word. */
export function Validation({ errors }: { errors: string[] }) {
  const id = useId()
  if (errors.length === 0) return null
  return (
    <section className="reports-card reports-card--warn" aria-labelledby={id}>
      <h2 className="reports-card__title" id={id}>{t('reports.invalid_title')}</h2>
      <p>{t('reports.invalid_body')}</p>
      <ul className="reports-checklist">{errors.map((c, i) => <li key={i}><bdi>{c}</bdi></li>)}</ul>
    </section>
  )
}

function sizeText(bytes: number): string {
  return bytes < 1024 ? tCount('reports.size_bytes', bytes, { n: formatNumber(bytes) })
    : t('reports.size_kb', { n: formatNumber(Math.round(bytes / 1024)) })
}

export function Files({ id, files }: { id: string; files: ReportFile[] }) {
  const download = useDownload()
  return (
    <>
      <ul className="reports-files">
        {files.map((f) => (
          <li key={f.name}>
            <span><span className="reports-files__name">{f.name}</span>
              <span className="reports-files__size">{sizeText(f.size)}</span></span>
            <button type="button" className="reports-link" disabled={download.isPending}
              aria-label={t('reports.download_label', { name: f.name })}
              onClick={() => download.mutate({ id, name: f.name })}>
              {t('reports.download')}
            </button>
          </li>
        ))}
      </ul>
      {download.isError && <Problem error={download.error} />}
    </>
  )
}
