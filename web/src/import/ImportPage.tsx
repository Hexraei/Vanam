import { useEffect, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { t } from '../i18n'
import { AttentionView } from './AttentionView'
import { CopyingView } from './CopyingView'
import {
  importKeys, isMine, useImportBatch, useImportCurrent, useImportOptions,
  type Awaiting, type ImportOptions, type ImportState, type ImportStatus, type StartOut,
} from './data'
import { SettingsView } from './SettingsView'
import { StartView } from './StartView'
import { VerifiedView } from './VerifiedView'
import './import.css'

type View = 'auto' | 'start' | 'result'
const NEEDS_ATTENTION: ReadonlyArray<ImportState> = ['partial', 'interrupted', 'failed']
/** A just-started import that has shown nothing yet is not waited for longer than this. */
const AWAIT_MS = 30_000

function LoadError({ onRetry }: { onRetry(): void }) {
  return (
    <div className="import">
      <h1 className="t-page-title">{t('nav.import_sd')}</h1>
      <p role="alert" className="import-error">
        {t('import.error')}{' '}
        <button type="button" className="import-link" onClick={onRetry}>{t('import.retry_load')}</button>
      </p>
    </div>
  )
}

function Loading({ text = 'import.loading' }: { text?: 'import.loading' | 'import.batch_loading' }) {
  return (
    <div className="import">
      <h1 className="t-page-title">{t('nav.import_sd')}</h1>
      <p role="status">{t(text)}</p>
    </div>
  )
}

function ImportMain() {
  const options = useImportOptions()
  const queryClient = useQueryClient()
  const [awaiting, setAwaiting] = useState<Awaiting | null>(null)
  const current = useImportCurrent(awaiting)
  // The batch this page shows a result for: the one Start returned, or the one seen running.
  const [followId, setFollowId] = useState<number | null>(null)
  const [view, setView] = useState<View>('auto')
  const [cameFromResult, setCameFromResult] = useState(false)
  const [lastStatus, setLastStatus] = useState<ImportState | undefined>(undefined)

  const latest = current.data
  // /current falls back to the newest batch; when that is not ours, ask for ours by id.
  const needBatch = followId !== null && latest !== undefined && latest.batch_id !== followId
  const batch = useImportBatch(needBatch ? followId : null, awaiting)
  const status = needBatch ? batch.data : latest

  // A run that ends while this page is open shows its result (state adjusted during render).
  if (latest && latest.status !== lastStatus) {
    setLastStatus(latest.status)
    if (lastStatus === 'running' && latest.status !== 'running') setView('result')
  }
  // Watching a run that is not ours: follow it, unless we just started one ourselves.
  if (latest && latest.status === 'running' && latest.batch_id !== null && latest.batch_id !== followId
    && awaiting === null) {
    setFollowId(latest.batch_id)
  }
  // So does one that finished before the first poll could see it running.
  const mineSource = needBatch ? batch.data : latest
  if (awaiting !== null && latest !== undefined && latest.status !== 'running' && isMine(awaiting, mineSource)) {
    setAwaiting(null)
    setFollowId(mineSource?.batch_id ?? null)
    setView('result')
  }
  useEffect(() => {
    if (awaiting === null) return
    const timer = setTimeout(() => {
      setAwaiting(null)
      // Nothing ever showed itself for a start without a batch: do not fall back to an older result.
      if (awaiting.batchId === null) setView('start')
    }, AWAIT_MS)
    return () => clearTimeout(timer)
  }, [awaiting])

  const onStarted = (out: StartOut) => {
    const id = out.batch_id ?? null
    const known = id === null ? undefined : queryClient.getQueryData<ImportStatus>(importKeys.batch(id))
    setAwaiting({ batchId: id, baseline: known ?? (latest?.batch_id === id ? latest : undefined) })
    setFollowId(id)
    setView('auto')
  }

  if (options.isError || current.isError || (needBatch && batch.isError && awaiting === null)) {
    return <LoadError onRetry={() => { void options.refetch(); void current.refetch(); void batch.refetch() }} />
  }
  if (!options.data || !latest) return <Loading />

  const toStart = () => { setCameFromResult(true); setView('start') }
  if (latest.status === 'running') return <CopyingView status={latest} sources={options.data.sources} />
  if (awaiting !== null) {
    // Started, but the task has not shown itself yet: the scanning state, never an older result.
    const starting = { ...latest, status: 'running', kind: 'import', phase: 'scanning', scanning: true,
      done: 0, total: 0, found_so_far: 0, current_file: null, can_stop: false } as ImportStatus
    return <CopyingView status={starting} sources={options.data.sources} starting />
  }
  if (!status) return <Loading />
  const showResult = status.status !== 'none' && status.status !== 'running'
    && (view === 'result'
      || (view === 'auto'
        && (status.status === 'failed' || (NEEDS_ATTENTION.includes(status.status) && status.needs_acknowledgement))))

  if (status.status === 'running') return <CopyingView status={status} sources={options.data.sources} />
  if (showResult) {
    return status.status === 'complete'
      ? <VerifiedView status={status} options={options.data} onAnother={toStart} />
      : <AttentionView status={status} options={options.data} onClose={toStart} onStarted={onStarted} />
  }
  return (
    <StartView options={options.data} latest={status} focusHeading={cameFromResult}
      onViewResult={() => setView('result')} onStarted={onStarted} />
  )
}

function BatchResult({ status, options, activeElsewhere }: {
  status: ImportStatus; options: ImportOptions; activeElsewhere: boolean
}) {
  const navigate = useNavigate()
  const back = () => navigate('/import')
  if (status.status === 'running') return <CopyingView status={status} sources={options.sources} />
  if (status.status === 'complete') return <VerifiedView status={status} options={options} onAnother={back} />
  // Retry needs the card (source id present) and no other task running.
  return <AttentionView status={status} options={options} onClose={back} canRetry={!activeElsewhere}
    onStarted={back} />
}

/** One earlier import, opened from the history. */
function BatchPage({ id }: { id: number | null }) {
  const options = useImportOptions()
  const current = useImportCurrent()
  const batch = useImportBatch(id)
  if (id === null) return <NotFound />
  if (batch.isError && (batch.error as { status?: number }).status === 404) return <NotFound />
  if (options.isError || batch.isError || current.isError) {
    return <LoadError onRetry={() => { void options.refetch(); void batch.refetch(); void current.refetch() }} />
  }
  if (!options.data || !batch.data || !current.data) return <Loading text="import.batch_loading" />
  // Another task is running when the server says so, or when the latest status is running for a different batch.
  const activeElsewhere = options.data.running || (current.data.status === 'running' && current.data.batch_id !== id)
  return <BatchResult key={`${id}:${batch.data.status}`} status={batch.data} options={options.data}
    activeElsewhere={activeElsewhere} />
}

function NotFound() {
  return (
    <div className="import">
      <h1 className="t-page-title">{t('nav.import_sd')}</h1>
      <p role="alert" className="import-error">{t('import.batch_bad_id')}</p>
      <Link className="import-link" to="/import">{t('import.back')}</Link>
    </div>
  )
}

export function ImportPage() {
  const { pathname } = useLocation()
  const { id } = useParams()
  if (pathname === '/import/settings') return <SettingsView />
  if (id !== undefined) return <BatchPage id={/^\d{1,9}$/.test(id) ? Number(id) : null} />
  return <ImportMain />
}
