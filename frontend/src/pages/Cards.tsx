import { HardDriveDownload, RotateCcw } from 'lucide-react'
import type { FormEvent } from 'react'
import { useState } from 'react'
import { useDetectedCards, useImports, useRetryImport, useSubmitImport } from '../api/queries'
import type { ImportJob, ImportStep, ImportSummary } from '../api/types'
import { useT } from '../i18n/useT'
import { Chip } from '../ui/Chip'

const inputClass = 'min-h-11 w-full rounded-lg border border-line bg-surface px-3 text-ink placeholder:text-muted'
const labelClass = 'flex flex-col gap-1 text-sm font-medium text-ink'
const startClass = 'inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-accent px-4 font-medium text-white hover:brightness-110 disabled:opacity-50'
const retryClass = 'inline-flex min-h-11 items-center gap-2 rounded-lg border border-line bg-surface px-4 font-medium text-ink hover:bg-accent-soft'

const basename = (path: string) => path.split(/[\\/]/).filter(Boolean).pop() ?? path

function stepTone(state: string): 'neutral' | 'attn' | 'accent' {
  if (state === 'done' || state === 'skipped') return 'accent'
  if (state === 'running' || state === 'problem') return 'attn'
  return 'neutral'
}

function StepRow({ steps }: { steps: ImportStep[] }) {
  const t = useT()
  return (
    <ol className="flex flex-wrap gap-2" aria-label={t('import_steps')}>
      {steps.map((s) => (
        <li key={s.name}>
          <Chip tone={stepTone(s.state)}>
            {t(`import_step_${s.name}`)} · {t(`import_stepstate_${s.state}`)}
          </Chip>
        </li>
      ))}
    </ol>)
}

function SummaryLines({ summary }: { summary: ImportSummary }) {
  const t = useT()
  const lines = [
    t('import_summary_copied', { n: summary.copied }),
    summary.already_had > 0 ? t('import_summary_already_had', { n: summary.already_had }) : null,
    summary.not_media > 0 ? t('import_summary_not_media', { n: summary.not_media }) : null,
    summary.problems > 0 ? t('import_summary_problems', { n: summary.problems }) : null,
    summary.not_processed > 0
      ? t('import_summary_unreadable', { n: summary.not_processed }) : null,
    t('import_summary_new_events', { n: summary.new_events }),
    summary.protection_events > 0
      ? t('import_summary_protection', { n: summary.protection_events }) : null,
    t('import_summary_in_review', { n: summary.events_in_review }),
    summary.events_not_fully_analysed > 0
      ? t('import_summary_partly', { n: summary.events_not_fully_analysed }) : null,
  ].filter((line): line is string => line !== null)
  return (
    <ul className="flex list-disc flex-col gap-1 pl-5 text-sm text-ink">
      {lines.map((line) => <li key={line}>{line}</li>)}
      {summary.partial && <li className="text-attn">{t('import_summary_partial')}</li>}
    </ul>)
}

function JobCard({ job }: { job: ImportJob }) {
  const t = useT()
  const retry = useRetryImport()
  const title = job.label ?? basename(job.source)
  const hasIssues = job.steps.some((s) => s.state === 'problem')
    || job.problems.length > 0 || (job.summary?.partial ?? false)
  const stateTone = job.state === 'failed' ? 'protect'
    : job.state === 'done' && !hasIssues ? 'accent' : 'attn'
  const stateText = job.state === 'done' && hasIssues
    ? t('import_state_done_issues') : t(`import_state_${job.state}`)
  return (
    <li className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
      <div className="flex flex-wrap items-center gap-2">
        <HardDriveDownload aria-hidden className="size-5 text-muted" />
        <h2 className="text-lg font-semibold text-ink">{title}</h2>
        <Chip tone={stateTone}>{stateText}</Chip>
        {job.camera && <Chip>{job.camera}</Chip>}
      </div>
      <p className="break-all text-sm text-muted">{job.source}</p>
      <StepRow steps={job.steps} />
      {job.waiting && <p className="text-sm text-muted">{t('import_waiting', { what: job.waiting })}</p>}
      {job.state === 'failed' && job.error && (
        <p role="alert" className="rounded-lg bg-protect/10 p-3 text-sm text-protect">{job.error}</p>)}
      {job.summary && <SummaryLines summary={job.summary} />}
      {job.problems.length > 0 && (
        <div className="flex flex-col gap-1">
          <h3 className="text-sm font-medium text-attn">{t('import_problems')}</h3>
          <ul className="flex flex-col gap-1 text-sm text-muted">
            {job.problems.map((p) => (
              <li key={`${p.file}-${p.state}`}>
                <span className="font-medium text-ink">{p.file}</span>
                {p.error ? ` — ${p.error}` : ` — ${p.state}`}
              </li>))}
          </ul>
        </div>)}
      {job.can_retry && (
        <div>
          <button type="button" className={retryClass} disabled={retry.isPending}
                  onClick={() => retry.mutate(job.id)}>
            <RotateCcw aria-hidden className="size-4" />
            {t('import_retry')}
          </button>
        </div>)}
    </li>)
}

/** Cards: an officer or admin imports a card, watches it prepare, and retries problems. */
export function Cards() {
  const t = useT()
  const jobs = useImports().data ?? []
  const detected = useDetectedCards().data ?? []
  const submit = useSubmitImport()
  const [source, setSource] = useState('')
  const [camera, setCamera] = useState('')
  const [label, setLabel] = useState('')
  const [reused, setReused] = useState(false)

  const onSubmit = (e: FormEvent) => {
    e.preventDefault()
    if (!source.trim()) return
    submit.mutate({ source: source.trim(), camera: camera.trim() || undefined,
                    label: label.trim() || undefined }, {
      onSuccess: (res) => { setReused(!res.created); setSource(''); setLabel('') },
    })
  }

  return (
    <div className="flex flex-col gap-6 p-4">
      <h1 className="text-2xl font-bold text-ink">{t('import_title')}</h1>

      <form onSubmit={onSubmit} className="flex max-w-xl flex-col gap-3 rounded-lg border border-line bg-surface p-4">
        <h2 className="text-lg font-semibold text-ink">{t('import_start_heading')}</h2>
        {detected.length > 0 && (
          <div className="flex flex-col gap-2">
            <span className="text-sm font-medium text-ink">{t('import_detected')}</span>
            <div className="flex flex-wrap gap-2">
              {detected.map((c) => (
                <button key={c.path} type="button" onClick={() => setSource(c.path)}
                        className="min-h-11 rounded-lg border border-line bg-bg px-3 text-sm text-ink hover:bg-accent-soft">
                  {c.label}
                </button>))}
            </div>
          </div>)}
        <label className={labelClass}>
          {t('import_source')}
          <input required className={inputClass} value={source}
                 onChange={(e) => setSource(e.target.value)}
                 placeholder={t('import_source_placeholder')} />
        </label>
        <div className="flex flex-wrap gap-3">
          <label className={`${labelClass} min-w-40 flex-1`}>
            {t('import_camera')}
            <input className={inputClass} value={camera} onChange={(e) => setCamera(e.target.value)}
                   placeholder={t('import_camera_placeholder')} />
          </label>
          <label className={`${labelClass} min-w-40 flex-1`}>
            {t('import_label')}
            <input className={inputClass} value={label} onChange={(e) => setLabel(e.target.value)}
                   placeholder={t('import_label_placeholder')} />
          </label>
        </div>
        {submit.isError && (
          <p role="alert" className="rounded-lg bg-protect/10 p-3 text-sm text-protect">
            {submit.error.message}
          </p>)}
        {reused && !submit.isError && (
          <p className="text-sm text-muted">{t('import_already_running')}</p>)}
        <div>
          <button type="submit" className={startClass} disabled={submit.isPending || !source.trim()}>
            {submit.isPending ? t('import_submitting') : t('import_submit')}
          </button>
        </div>
      </form>

      {jobs.length === 0
        ? <p className="text-muted">{t('import_empty')}</p>
        : (
          <ul className="flex max-w-3xl flex-col gap-4">
            {jobs.map((job) => <JobCard key={job.id} job={job} />)}
          </ul>)}
    </div>)
}
