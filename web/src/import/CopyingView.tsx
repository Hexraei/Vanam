import { useRef } from 'react'
import type { ImportJob } from '../api/types'
import { sdCardOnLight } from '../assets/manifest'
import { formatNumber } from '../home/format'
import { t, tCount, type CopyKey } from '../i18n'
import { canStop, describeApiError, isStopRace, percent, stepOf, useStopImport } from './data'
import { StepRows } from './StepRows'
import { useHeadingFocus } from './useHeadingFocus'
import './import.css'

const folderName = (path: string) => path.split(/[\\/]/).filter(Boolean).pop() ?? path

/** An import that is waiting or running: the copy with its progress, then the later steps. */
export function CopyingView({ job, note }: { job: ImportJob; note?: CopyKey | null }) {
  const heading = useHeadingFocus<HTMLHeadingElement>(false)
  const stop = useStopImport()
  const sent = useRef(false)
  const copy = stepOf(job, 'copy')
  const queued = job.state === 'queued'
  const copied = copy.state === 'done' || copy.state === 'problem'
  const done = copy.done ?? 0
  const total = copy.total ?? 0
  const pct = percent(done, total)
  const stopping = Boolean(job.stopping) || stop.isPending || stop.isSuccess
  const title: CopyKey = queued ? 'import.queued_title' : copied ? 'import.preparing_title' : 'import.copying_title'

  function onStop() {
    if (sent.current) return
    sent.current = true
    stop.mutate(undefined, { onError: () => { sent.current = false } })
  }

  return (
    <div className="import">
      <h1 className="t-page-title import__heading" tabIndex={-1} ref={heading}>{t(title)}</h1>
      <p className="import__sub">{t(copied ? 'import.copy_ended' : 'import.keep_connected')}</p>
      {note && <p role="status" className="t-body">{t(note)}</p>}

      <section className="import-card" aria-label={t('import.progress_label')}>
        <div className="import-card__top">
          <p className="import-count" aria-live="polite">
            {total > 0
              ? tCount('import.progress', total, { done: formatNumber(done), n: formatNumber(total) })
              : t(queued ? 'import.waiting' : 'import.scanning')}
          </p>
          <img className="import-art" src={sdCardOnLight} alt="" aria-hidden="true" />
        </div>
        {queued && total > 0 && <p className="import-status">{t('import.waiting')}</p>}
        <div className="import-progress" role="progressbar" aria-label={t('import.progress_label')}
          aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} data-percent={pct}>
          <div className={`import-progress__fill import-progress__fill--p${pct}`} />
        </div>
        {total > 0 && <p className="import-fromto">{t('import.progress_hint')}</p>}
        <p className="import-fromto">
          {t('import.from_label')} <bdi>{folderName(job.source)}</bdi>
        </p>
      </section>

      <StepRows job={job} />

      {stop.isError && !isStopRace(stop.error) && (
        <p role="alert" className="import-error">{t(describeApiError(stop.error))}</p>
      )}
      <div className="import-actions">
        {canStop(job) ? (
          <>
            <span className="t-small">{t('import.stop_hint')}</span>
            <button type="button" className="btn btn-primary" onClick={onStop} disabled={stopping}>
              {stopping ? t('import.stopping') : t('import.stop')}
            </button>
          </>
        ) : queued ? <span /> : <span className="t-small">{t('import.stop_unavailable')}</span>}
      </div>
    </div>
  )
}
