import { useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { ApiError } from '../api/client'
import type { ImportJob } from '../api/types'
import { useSession } from '../auth/SessionProvider'
import { t, type CopyKey } from '../i18n'
import { AttentionView } from './AttentionView'
import { CopyingView } from './CopyingView'
import { canImport, isActive, needsAcknowledgement, outcomeOf, useCards, useJob, useJobs } from './data'
import { SettingsView } from './SettingsView'
import { StartView } from './StartView'
import { VerifiedView } from './VerifiedView'
import './import.css'

function Message({ text, children }: { text?: CopyKey; children?: React.ReactNode }) {
  return (
    <div className="import">
      <h1 className="t-page-title">{t('nav.import_sd')}</h1>
      {text && <p role="status">{t(text)}</p>}
      {children}
    </div>
  )
}

function LoadError({ onRetry }: { onRetry(): void }) {
  return (
    <Message>
      <p role="alert" className="import-error">
        {t('import.error')}{' '}
        <button type="button" className="import-link" onClick={onRetry}>{t('import.retry_load')}</button>
      </p>
    </Message>
  )
}

/** One import, whatever it is doing. */
function JobView({ job, note, onDone, onStarted }: {
  job: ImportJob; note?: CopyKey | null; onDone(): void; onStarted(job: ImportJob): void
}) {
  if (isActive(job)) return <CopyingView job={job} note={note} />
  // The key gives a re-run its own screen: old messages and typed reasons do not carry over.
  const key = `${job.id}:${job.finished_at}`
  return outcomeOf(job) === 'complete'
    ? <VerifiedView key={key} job={job} onAnother={onDone} onStarted={onStarted} />
    : <AttentionView key={key} job={job} onClose={onDone} onStarted={onStarted} />
}

const takesOver = (j: ImportJob): boolean =>
  j.state === 'failed' || j.state === 'cancelled' || (outcomeOf(j) === 'partial' && needsAcknowledgement(j))

function ImportMain() {
  const cards = useCards()
  const jobs = useJobs()
  // The import this page shows, by the id the server gave it: never "whichever is newest".
  const [followId, setFollowId] = useState<number | null>(null)
  const [note, setNote] = useState<CopyKey | null>(null)
  const [backFromResult, setBackFromResult] = useState(false)
  const followed = useJob(followId)

  const latest = jobs.data?.[0]
  if (followId === null && jobs.data) {
    // An import that is going on is shown; so is the newest one if it needs attention, until closed.
    const going = jobs.data.find((j) => j.state === 'running') ?? jobs.data.filter(isActive).pop()
    const id = going?.id ?? (!backFromResult && latest && takesOver(latest) ? latest.id : null)
    if (id !== null) setFollowId(id)
  }

  if (followId !== null) {
    if (followed.data) {
      return (
        <JobView job={followed.data} note={note}
          onStarted={(job) => { setNote(null); setFollowId(job.id) }}
          onDone={() => { setNote(null); setBackFromResult(true); setFollowId(null) }} />
      )
    }
    if (followed.isError) return <LoadError onRetry={() => void followed.refetch()} />
    return <Message text="import.batch_loading" />
  }
  if (cards.data && jobs.data) {
    return (
      <StartView cards={cards.data} latest={latest} focusHeading={backFromResult}
        onStarted={(job, created) => {
          setNote(created ? null : 'import.already_importing')
          setFollowId(job.id)
        }} />
    )
  }
  if (cards.isError || jobs.isError) return <LoadError onRetry={() => { void cards.refetch(); void jobs.refetch() }} />
  return <Message text="import.loading" />
}

/** One earlier import, opened from the history. */
function JobPage({ id }: { id: number | null }) {
  const navigate = useNavigate()
  const job = useJob(id)
  if (id === null || (job.error instanceof ApiError && job.error.status === 404)) {
    return (
      <Message>
        <p role="alert" className="import-error">{t('import.batch_bad_id')}</p>
        <Link className="import-link" to="/import">{t('import.back')}</Link>
      </Message>
    )
  }
  if (job.data) return <JobView job={job.data} onDone={() => navigate('/import')} onStarted={() => undefined} />
  if (job.isError) return <LoadError onRetry={() => void job.refetch()} />
  return <Message text="import.batch_loading" />
}

export function ImportPage() {
  const { pathname } = useLocation()
  const { id } = useParams()
  const { user } = useSession()
  if (!canImport(user.role)) {
    return <Message><p className="t-body">{t('import.role_note')}</p></Message>
  }
  if (pathname === '/import/settings') return <SettingsView />
  if (id !== undefined) return <JobPage key={id} id={/^\d{1,9}$/.test(id) ? Number(id) : null} />
  return <ImportMain />
}
