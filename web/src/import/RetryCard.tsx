import { useRef } from 'react'
import type { ImportJob } from '../api/types'
import { t } from '../i18n'
import { describeApiError, stepOf, useRetryImport } from './data'

/** Runs the same import again. The server keeps its card, camera and label, so none is sent. */
export function RetryCard({ job, onStarted }: { job: ImportJob; onStarted(job: ImportJob): void }) {
  const retry = useRetryImport()
  const sending = useRef(false)
  if (!job.can_retry) return null

  function onRetry() {
    if (sending.current) return
    sending.current = true
    retry.mutate(job.id, {
      onSuccess: onStarted,
      onSettled: () => { sending.current = false },
    })
  }
  return (
    <section className="import-card">
      <p className="t-small">{t(stepOf(job, 'copy').state === 'done' ? 'import.retry_hint_steps' : 'import.retry_hint')}</p>
      <div>
        <button type="button" className="btn btn-primary" onClick={onRetry} disabled={retry.isPending}>
          {retry.isPending ? t('import.retrying') : t('import.retry')}
        </button>
      </div>
      {retry.error && <p role="alert" className="import-error">{t(describeApiError(retry.error))}</p>}
    </section>
  )
}
