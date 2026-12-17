import { AlertTriangle, ArrowRight, Check, Circle, FolderInput, Inbox, Loader2, MinusCircle, RotateCcw, ShieldAlert, Upload, Usb, X } from 'lucide-react'
import type { DragEvent, FormEvent } from 'react'
import { useState } from 'react'
import { useDetectedCards, useImports, useRetryImport, useSubmitImport, useUploadImport } from '../api/queries'
import type { ImportJob, ImportStep, ImportStepState, ImportSummary } from '../api/types'
import { useT } from '../i18n/useT'
import { Button } from '../ui/Button'
import { Card, EmptyState, PageHeader } from '../ui/Card'
import { Chip } from '../ui/Chip'

const inputClass = 'min-h-12 w-full rounded-xl border border-line-strong bg-surface-2 px-4 font-normal text-ink outline-none transition-colors duration-100 placeholder:text-muted hover:border-ink/40 focus:border-accent focus:bg-surface focus:ring-4 focus:ring-accent/15'
const labelClass = 'flex flex-col gap-1.5 text-sm font-semibold text-ink-soft'

const basename = (path: string) => path.split(/[\\/]/).filter(Boolean).pop() ?? path

const STEP_LOOK: Record<ImportStepState, { icon: typeof Check, dot: string, text: string }> = {
  done: { icon: Check, dot: 'bg-accent text-white', text: 'text-ink' },
  skipped: { icon: MinusCircle, dot: 'bg-accent-soft text-accent', text: 'text-muted' },
  running: { icon: Loader2, dot: 'bg-sun text-ink', text: 'text-ink' },
  problem: { icon: AlertTriangle, dot: 'bg-attn text-white', text: 'text-attn' },
  pending: { icon: Circle, dot: 'bg-surface-2 text-line-strong ring-1 ring-line-strong', text: 'text-muted' },
}

/** The import pipeline as a stepper: copy, read videos, analyse, group. */
function StepRow({ steps }: { steps: ImportStep[] }) {
  const t = useT()
  return (
    <ol className="grid grid-cols-2 gap-2 sm:grid-cols-4" aria-label={t('import_steps')}>
      {steps.map((s, i) => {
        const look = STEP_LOOK[s.state]
        const Icon = look.icon
        return (
          <li key={s.name} className="flex min-w-0 flex-col gap-2 rounded-xl bg-surface-2 p-2.5 ring-1 ring-inset ring-line">
            <span className="flex items-center gap-2">
              <span aria-hidden className={`grid size-6 shrink-0 place-items-center rounded-full ${look.dot}`}>
                <Icon className={`size-3.5 ${s.state === 'running' ? 'animate-spin' : ''}`} />
              </span>
              <span aria-hidden className="font-mono text-[0.6875rem] text-muted">{String(i + 1).padStart(2, '0')}</span>
            </span>
            <span className={`flex min-w-0 flex-col text-sm leading-tight ${look.text}`}>
              <span className="font-semibold">{t(`import_step_${s.name}`)}</span>
              <span className="mt-0.5 font-mono text-[0.6875rem] uppercase tracking-wide text-muted">{t(`import_stepstate_${s.state}`)}</span>
            </span>
          </li>)
      })}
    </ol>)
}

function SummaryLines({ summary }: { summary: ImportSummary }) {
  const t = useT()
  const lines: { text: string, tone?: 'protect' | 'attn' }[] = [
    { text: t('import_summary_copied', { n: summary.copied }) },
    summary.already_had > 0 ? { text: t('import_summary_already_had', { n: summary.already_had }) } : null,
    summary.not_media > 0 ? { text: t('import_summary_not_media', { n: summary.not_media }) } : null,
    summary.problems > 0 ? { text: t('import_summary_problems', { n: summary.problems }), tone: 'attn' as const } : null,
    summary.not_processed > 0
      ? { text: t('import_summary_unreadable', { n: summary.not_processed }), tone: 'attn' as const } : null,
    { text: t('import_summary_new_events', { n: summary.new_events }) },
    summary.protection_events > 0
      ? { text: t('import_summary_protection', { n: summary.protection_events }), tone: 'protect' as const } : null,
    { text: t('import_summary_in_review', { n: summary.events_in_review }) },
    summary.events_not_fully_analysed > 0
      ? { text: t('import_summary_partly', { n: summary.events_not_fully_analysed }), tone: 'attn' as const } : null,
  ].filter((line): line is { text: string, tone?: 'protect' | 'attn' } => line !== null)
  return (
    <ul className="grid gap-x-6 gap-y-1.5 text-sm text-ink sm:grid-cols-2">
      {lines.map(({ text, tone }) => (
        <li key={text} className="flex items-start gap-2">
          {tone === 'protect'
            ? <ShieldAlert aria-hidden className="mt-0.5 size-4 shrink-0 text-protect" />
            : tone === 'attn'
              ? <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0 text-attn" />
              : <Check aria-hidden className="mt-0.5 size-4 shrink-0 text-accent" />}
          <span>{text}</span>
        </li>))}
      {summary.partial && (
        <li className="flex items-start gap-2 text-attn">
          <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0" />
          <span>{t('import_summary_partial')}</span>
        </li>)}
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
  const dot = job.state === 'failed' ? 'bg-protect' : job.state === 'running' ? 'bg-sun' : hasIssues ? 'bg-attn' : 'bg-accent'
  return (
    <li className="relative pl-8">
      <span aria-hidden className={`absolute left-0 top-6 size-3.5 rounded-full ring-4 ring-bg ${dot}`} />
      <Card className="flex flex-col gap-4 p-4 sm:p-6">
        <div className="flex flex-wrap items-start gap-x-3 gap-y-2">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="font-display text-xl font-semibold leading-tight text-ink">{title}</h3>
              <Chip tone={stateTone}
                    icon={job.state === 'running' ? <Loader2 aria-hidden className="size-3.5 animate-spin" /> : undefined}>
                {stateText}
              </Chip>
              {job.camera && <Chip>{job.camera}</Chip>}
            </div>
            <p className="mt-1.5 break-all font-mono text-xs text-muted">{job.source}</p>
          </div>
        </div>
        <StepRow steps={job.steps} />
        {job.waiting && <p className="text-sm text-muted">{t('import_waiting', { what: job.waiting })}</p>}
        {job.state === 'failed' && job.error && (
          <p role="alert" className="flex items-start gap-2 rounded-xl bg-protect-soft p-3 text-sm text-protect ring-1 ring-inset ring-protect/25">
            <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0" />
            <span>{job.error}</span>
          </p>)}
        {job.summary && <SummaryLines summary={job.summary} />}
        {job.problems.length > 0 && (
          <div className="flex flex-col gap-2">
            <h4 className="font-mono text-xs font-semibold uppercase tracking-wide text-attn">{t('import_problems')}</h4>
            <ul className="flex flex-col divide-y divide-line rounded-xl text-sm ring-1 ring-line">
              {job.problems.map((p) => (
                <li key={`${p.file}-${p.state}`} className="flex flex-wrap gap-x-3 px-3 py-2">
                  <span className="font-mono text-xs font-medium leading-5 text-ink">{p.file}</span>
                  <span className="text-muted">{p.error || p.state}</span>
                </li>))}
            </ul>
          </div>)}
        {job.can_retry && (
          <div>
            <Button disabled={retry.isPending} onClick={() => retry.mutate(job.id)}>
              <RotateCcw aria-hidden className={`size-4 ${retry.isPending ? 'animate-spin' : ''}`} />
              {t('import_retry')}
            </Button>
          </div>)}
      </Card>
    </li>)
}

/** Cards: an officer or admin imports a card, watches it prepare, and retries problems. */
export function Cards() {
  const t = useT()
  const jobs = useImports().data ?? []
  const detected = useDetectedCards().data ?? []
  const submit = useSubmitImport()
  const upload = useUploadImport()
  const [source, setSource] = useState('')
  const [camera, setCamera] = useState('')
  const [label, setLabel] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [reused, setReused] = useState(false)
  const [dragging, setDragging] = useState(false)

  const uploading = files.length > 0
  const pending = submit.isPending || upload.isPending
  const failed = submit.isError ? submit.error : upload.isError ? upload.error : null

  const onSubmit = (e: FormEvent) => {
    e.preventDefault()
    const cam = camera.trim() || undefined
    const lab = label.trim() || undefined
    if (uploading) {
      upload.mutate({ files, camera: cam, label: lab }, {
        onSuccess: () => { setFiles([]); setLabel('') },
      })
      return
    }
    if (!source.trim()) return
    submit.mutate({ source: source.trim(), camera: cam, label: lab }, {
      onSuccess: (res) => { setReused(!res.created); setSource(''); setLabel('') },
    })
  }

  const onDrop = (e: DragEvent<HTMLLabelElement>) => {
    e.preventDefault()
    setDragging(false)
    const dropped = Array.from(e.dataTransfer.files ?? [])
    if (dropped.length > 0) setFiles(dropped)
  }

  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-10 px-4 py-8 sm:px-8 sm:py-10">
      <PageHeader title={t('import_title')} />

      <form onSubmit={onSubmit} className="flex flex-col gap-6 rounded-3xl bg-surface p-4 ring-1 ring-line sm:p-8">
        <h2 className="sr-only">{t('import_start_heading')}</h2>
        <div className="grid gap-4 md:grid-cols-2">
          <label onDragOver={(e) => { e.preventDefault(); setDragging(true) }}
                 onDragLeave={() => setDragging(false)} onDrop={onDrop}
                 className={`flex min-h-56 cursor-pointer flex-col items-center justify-center gap-3 rounded-2xl border-2 border-dashed px-6 py-8 text-center transition-colors duration-100 ${
                   dragging ? 'border-accent bg-accent-soft' : uploading ? 'border-accent bg-accent-tint' : 'border-line-strong bg-surface-2 hover:border-ink/50'}`}>
            <span aria-hidden className="grid size-14 place-items-center rounded-full bg-ink text-sun">
              <Upload className="size-6" />
            </span>
            <span className="font-display text-xl font-semibold text-ink">{t('import_upload_choose')}</span>
            <span className="text-sm text-muted">{t('import_upload_hint')}</span>
            <input data-testid="upload-input" type="file" multiple className="sr-only"
                   accept=".jpg,.jpeg,.png,.mp4,.avi,.mov,image/*,video/*"
                   onChange={(e) => setFiles(Array.from(e.target.files ?? []))} />
          </label>

          <div className="flex flex-col gap-4 rounded-2xl bg-stage p-5 text-white">
            {uploading ? (
              <div className="flex flex-1 flex-col items-start justify-center gap-3">
                <span className="inline-flex items-center gap-2 rounded-full bg-sun py-1 pl-3 pr-1 text-sm font-semibold text-ink">
                  <FolderInput aria-hidden className="size-4" />
                  <span>{t('import_upload_selected', { n: files.length })}</span>
                  <button type="button" aria-label={t('import_upload_clear')}
                          className="grid size-8 place-items-center rounded-full hover:bg-ink/10"
                          onClick={() => setFiles([])}>
                    <X aria-hidden className="size-4" />
                  </button>
                </span>
              </div>
            ) : (
              <>
                {detected.length > 0 && (
                  <div className="flex flex-col gap-2">
                    <span className="font-mono text-xs font-medium uppercase tracking-[0.14em] text-stage-muted">{t('import_detected')}</span>
                    <div className="flex flex-wrap gap-2">
                      {detected.map((c) => (
                        <button key={c.path} type="button" onClick={() => { setFiles([]); setSource(c.path) }}
                                aria-pressed={source === c.path}
                                className={`inline-flex min-h-11 items-center gap-2 rounded-full px-4 text-sm font-semibold transition-colors duration-100 ${
                                  source === c.path ? 'bg-sun text-ink' : 'text-white ring-1 ring-stage-line hover:bg-white/10'}`}>
                          <Usb aria-hidden className="size-4" />
                          {c.label}
                        </button>))}
                    </div>
                  </div>)}
                <label className="flex flex-col gap-1.5 text-sm font-semibold text-white/85">
                  {t('import_source')}
                  <input required value={source} onChange={(e) => setSource(e.target.value)}
                         placeholder={t('import_source_placeholder')}
                         className="min-h-12 w-full rounded-xl border border-stage-line bg-stage-2 px-4 font-mono text-sm font-normal text-white outline-none transition-colors duration-100 placeholder:text-stage-muted hover:border-white/30 focus:border-sun focus:ring-4 focus:ring-sun/20" />
                </label>
              </>)}
          </div>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <label className={labelClass}>
            {t('import_camera')}
            <input className={`${inputClass} font-mono`} value={camera} onChange={(e) => setCamera(e.target.value)}
                   placeholder={t('import_camera_placeholder')} />
          </label>
          <label className={labelClass}>
            {t('import_label')}
            <input className={inputClass} value={label} onChange={(e) => setLabel(e.target.value)}
                   placeholder={t('import_label_placeholder')} />
          </label>
        </div>
        {failed && (
          <p role="alert" className="flex items-start gap-2 rounded-xl bg-protect-soft p-3 text-sm text-protect ring-1 ring-inset ring-protect/25">
            <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0" />
            <span>{failed.message}</span>
          </p>)}
        {reused && !failed && !uploading && (
          <p className="text-sm text-muted">{t('import_already_running')}</p>)}
        <Button variant="primary" size="lg" type="submit" className="self-stretch sm:self-end"
                disabled={pending || (!uploading && !source.trim())}>
          {pending && <Loader2 aria-hidden className="size-4 animate-spin" />}
          {pending
            ? (uploading ? t('import_uploading') : t('import_submitting'))
            : (uploading ? t('import_upload_submit') : t('import_submit'))}
          {!pending && <ArrowRight aria-hidden className="size-5" />}
        </Button>
      </form>

      <section aria-labelledby="imports-heading" className="flex min-w-0 flex-col gap-5">
        <h2 id="imports-heading" className="font-display text-3xl font-semibold tracking-tight text-ink">{t('import_history')}</h2>
        {jobs.length === 0
          ? (
            <Card>
              <EmptyState icon={<Inbox className="size-8" />} title={t('import_empty')} />
            </Card>)
          : (
            <ul className="relative flex flex-col gap-5 before:absolute before:bottom-6 before:left-[0.4375rem] before:top-6 before:w-px before:bg-line-strong">
              {jobs.map((job) => <JobCard key={job.id} job={job} />)}
            </ul>)}
      </section>
    </div>)
}
