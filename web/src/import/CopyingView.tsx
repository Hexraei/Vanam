import { useRef } from 'react'
import { sdCardOnLight } from '../assets/manifest'
import { formatNumber } from '../home/format'
import { t, tCount, type CopyKey } from '../i18n'
import { canStop, describeApiError, isStopRace, percent, sourceName, useStopImport, type ImportStatus, type SourceOut } from './data'
import { FileSentence } from './FileSentence'
import { useHeadingFocus } from './useHeadingFocus'
import './import.css'

type Phase = NonNullable<ImportStatus['phase']>
const PHASE_KEY: Record<Phase, CopyKey> = {
  scanning: 'import.phase_scanning', copying: 'import.phase_copying',
  second_copy: 'import.phase_second_copy', checking: 'import.phase_checking', done: 'import.phase_done',
}
const PHASES: Record<NonNullable<ImportStatus['kind']>, Phase[]> = {
  import: ['scanning', 'copying', 'second_copy'], backup: ['second_copy'], recheck: ['checking'],
}
const TITLE: Record<NonNullable<ImportStatus['kind']>, CopyKey> = {
  import: 'import.copying_title', backup: 'import.backup_title', recheck: 'import.recheck_title',
}

export function CopyingView({ status, sources, starting = false }: {
  status: ImportStatus; sources: SourceOut[]
  /** The import was just started and has shown nothing yet: say nothing about stopping. */
  starting?: boolean
}) {
  const heading = useHeadingFocus<HTMLHeadingElement>(false)
  const stop = useStopImport()
  const sent = useRef(false)
  const kind = status.kind ?? 'import'
  const name = sourceName(status, sources)
  const scanning = status.scanning || status.total === 0
  const pct = percent(status.done, status.total)
  const stoppable = canStop(status)
  const stopping = status.stopping || stop.isPending || stop.isSuccess
  const phases = PHASES[kind]
  const at = status.phase ? phases.indexOf(status.phase) : -1
  const sc = status.second_copy
  const second = status.phase === 'second_copy' || sc.total > 0 || sc.verified > 0
    ? (sc.total > 0 || sc.verified > 0
      ? t('import.second_verified', { verified: formatNumber(sc.verified), total: formatNumber(sc.total) })
      : t('import.no_second_copy'))
    : t('import.row_second_pending')

  function onStop() {
    if (sent.current) return
    sent.current = true
    stop.mutate(undefined, { onError: () => { sent.current = false } })
  }

  return (
    <div className="import">
      <h1 className="t-page-title import__heading" tabIndex={-1} ref={heading}>{t(TITLE[kind])}</h1>
      <p className="import__sub">{t('import.keep_connected')}</p>

      <section className="import-card" aria-label={t('import.progress_label')}>
        <div className="import-card__top">
          <p className="import-count" aria-live="polite">
            {scanning
              ? tCount('import.scanning_found', status.found_so_far, { n: formatNumber(status.found_so_far) })
              : tCount('import.progress', status.total, { done: formatNumber(status.done), n: formatNumber(status.total) })}
          </p>
          <img className="import-art" src={sdCardOnLight} alt="" aria-hidden="true" />
        </div>
        {scanning && <p className="import-status">{t('import.scanning')}</p>}
        <div className="import-progress" role="progressbar" aria-label={t('import.progress_label')}
          aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} data-percent={pct}>
          <div className={`import-progress__fill import-progress__fill--p${pct}`} />
        </div>
        <p className="import-fromto">
          {name ? t('import.from_to', { source: name }) : t('import.from_to_unknown')}
        </p>
        {status.current_file && !stopping && (
          <p className="import-fromto"><FileSentence k="import.current_file" file={status.current_file} /></p>
        )}
        <ol className="import-phases" aria-label={t('import.phases_label')}>
          {phases.map((p, i) => (
            <li key={p} className={`import-phase${i < at ? ' import-phase--done' : ''}${i === at ? ' import-phase--current' : ''}`}
              aria-current={i === at ? 'step' : undefined}>
              {t(PHASE_KEY[p])}
            </li>
          ))}
        </ol>
      </section>

      <ul className="import-rows">
        <li className="import-row">
          <div><p className="import-row__name">{t('import.row_originals')}</p>
            <p className="import-row__hint">{t('import.row_originals_hint')}</p></div>
          <span className="import-row__value">{formatNumber(status.done)}</span>
        </li>
        <li className="import-row">
          <div><p className="import-row__name">{t('import.row_checksum')}</p>
            <p className="import-row__hint">{t('import.row_checksum_hint')}</p></div>
          <span className="import-row__value">{formatNumber(status.done)}</span>
        </li>
        <li className="import-row">
          <div><p className="import-row__name">{t('import.row_analysis')}</p>
            <p className="import-row__hint">{t('import.row_analysis_hint')}</p></div>
        </li>
        <li className="import-row">
          <div><p className="import-row__name">{t('import.row_second')}</p></div>
          <span className="import-row__value">{second}</span>
        </li>
      </ul>

      {stop.isError && !isStopRace(stop.error) && (
        <p role="alert" className="import-error">{t(describeApiError(stop.error))}</p>
      )}
      <div className="import-actions">
        {stoppable ? (
          <>
            <span className="t-small">{t('import.stop_hint')}</span>
            <button type="button" className="btn btn-primary" onClick={onStop} disabled={stopping}>
              {stopping ? t('import.stopping') : t('import.stop')}
            </button>
          </>
        ) : starting ? <span /> : (
          <span className="t-small">{t('import.stop_unavailable')}</span>
        )}
      </div>
    </div>
  )
}
