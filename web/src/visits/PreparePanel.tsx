import { Link } from 'react-router-dom'
import type { StepName, VisitsBatch, VisitsBatchesOut } from '../api/types'
import { useSession } from '../auth/SessionProvider'
import { formatNumber } from '../home/format'
import { t, tCount, type CopyKey } from '../i18n'
import { canPrepare, describeError, isRunning, usePrepare } from './data'

const STEP: Record<StepName, CopyKey> = {
  copy: 'import.step_copy', frames: 'import.step_frames', analyse: 'import.step_analyse', group: 'import.step_group',
}

function Card({ title, alert = false, children }: { title: CopyKey; alert?: boolean; children: React.ReactNode }) {
  return (
    <section className="visits-card" role={alert ? 'alert' : undefined} aria-label={t(title)}>
      <h2 className="visits-card__title">{t(title)}</h2>
      {children}
    </section>
  )
}

function videoText(batch: VisitsBatch, reason: VisitsBatchesOut['video']['reason']): string {
  const n = batch.videos_waiting
  const base = reason === 'ffmpeg_missing' ? 'visits.video_ffmpeg'
    : reason === 'interval_missing' ? 'visits.video_interval' : 'visits.video_waiting'
  return tCount(base, n, { n: formatNumber(n) })
}

function Running({ batch }: { batch: VisitsBatch }) {
  const { job } = batch
  const text = job?.waiting ? t('visits.running_waiting')
    : job?.state === 'running' && job.step ? t('visits.running_step', { step: t(STEP[job.step]) })
      : t('visits.running_queued')
  return (
    <Card title="visits.running_title">
      <p role="status">{text}</p>
      <p className="visits-quiet">{t('visits.running_body')}</p>
    </Card>
  )
}

/** Everything about getting an import ready: what is missing, what runs, what went wrong. */
export function PreparePanel({ batch, info }: { batch: VisitsBatch; info: VisitsBatchesOut }) {
  const { user } = useSession()
  const prepare = usePrepare()
  const failed = batch.job?.state === 'failed'
  const step = batch.job?.step
  const videos = batch.videos_waiting > 0 && !isRunning(batch)
    && <p className="visits-note">{videoText(batch, info.video.reason)}</p>

  if (isRunning(batch)) return <Running batch={batch} />
  if (batch.blocked === 'copy_unfinished') {
    return (
      <Card title="visits.copy_title">
        <p>{t('visits.copy_body')}</p>
        <p><Link className="visits-link" to="/import">{t('visits.copy_link')}</Link></p>
      </Card>
    )
  }
  if (!batch.needs_prepare) return videos || null
  return (
    <>
      {failed && (
        <Card title="visits.failed_title" alert>
          <p>{t(step === 'analyse' ? 'visits.failed_analyse' : step === 'group' ? 'visits.failed_group' : 'visits.failed_other')}</p>
        </Card>
      )}
      {batch.blocked === 'settings_missing' ? (
        <Card title="visits.settings_title">
          <p>{t('visits.settings_body')}</p>
          <ul className="visits-keys">{info.settings.missing.map((k) => <li key={k}><code>{k}</code></li>)}</ul>
        </Card>
      ) : (
        <Card title={batch.visits > 0 ? 'visits.update_title' : 'visits.prepare_title'}>
          <p>{t('visits.prepare_body')}</p>
          {canPrepare(user.role) ? (
            <div>
              <button type="button" className="btn visits-cta" disabled={prepare.isPending}
                onClick={() => prepare.mutate(batch.id)}>
                {t(prepare.isPending ? 'visits.preparing' : 'visits.prepare')}
              </button>
            </div>
          ) : <p className="visits-quiet">{t('visits.prepare_role')}</p>}
        </Card>
      )}
      {prepare.error && <p role="alert" className="visits-note">{t(describeError(prepare.error))}</p>}
      {videos}
    </>
  )
}
