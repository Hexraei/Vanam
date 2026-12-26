import { useEffect, useRef } from 'react'
import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { ApiError, api, isSessionLost } from '../api/client'
import type { ImportBody, ImportJob, ImportStatus, ImportStep, Role, StepName } from '../api/types'
import type { CopyKey } from '../i18n'

// --- who may do what (the server checks again; this only decides what to show) ---
export const canImport = (role: Role): boolean => role !== 'protection'
export const canAcknowledge = (role: Role): boolean => role === 'range_officer' || role === 'admin'

// --- reading ---
export const POLL_MS = 1000
export const importKeys = {
  all: ['import'] as const,
  cards: ['import', 'cards'] as const,
  jobs: ['import', 'jobs'] as const,
  job: (id: number) => ['import', 'job', id] as const,
  targets: ['import', 'targets'] as const,
}

export const isActive = (j: ImportJob): boolean => j.state === 'queued' || j.state === 'running'
/** Something will still change by itself: the import, or a second copy or re-check of it. */
const isMoving = (j: ImportJob | undefined): boolean => j !== undefined && (isActive(j) || Boolean(j.activity))

/** The cards the server offers. Nothing else can be imported from here: no path is ever typed. */
export function useCards(enabled = true) {
  return useQuery({ queryKey: importKeys.cards, queryFn: () => api.get('/api/imports/cards'), staleTime: 0, enabled })
}

/** The latest imports, newest first. Not polled: the server builds every entry on each request. */
export function useJobs(enabled = true) {
  return useQuery({
    queryKey: importKeys.jobs, queryFn: () => api.get('/api/imports').then((r) => r.jobs), staleTime: 0, enabled,
  })
}

/** The disks a second copy may go to: folders under the project's own backup settings. */
export function useBackupTargets(enabled = true) {
  return useQuery({
    queryKey: importKeys.targets, queryFn: () => api.get('/api/import/backup-targets'), staleTime: 0, enabled,
  })
}

/**
 * What /api/imports does not say about a job (can it be stopped, is there a second copy, was it
 * re-checked, must it be acknowledged, is something running on it) comes from the batch route.
 */
export function mergeStatus(job: ImportJob, s: ImportStatus): ImportJob {
  const working = s.status === 'running' && (s.kind === 'backup' || s.kind === 'recheck')
  return {
    ...job,
    can_stop: s.can_stop === true,
    stopping: s.stopping,
    needs_acknowledgement: s.needs_acknowledgement,
    second_copy: s.second_copy,
    recheck: s.recheck,
    activity: working ? s.kind as 'backup' | 'recheck' : null,
  }
}

/** The job, with its batch's status when it has one. A status that cannot be read leaves the job as it is. */
async function loadJob(id: number): Promise<ImportJob> {
  const job = await api.get('/api/imports/{job_id}', { params: { job_id: id } })
  if (job.batch_id === null) return job
  try {
    return mergeStatus(job, await api.get('/api/import/batches/{batch_id}', { params: { batch_id: job.batch_id } }))
  } catch (e) {
    if (isSessionLost(e)) throw e
    return job
  }
}

/** Puts a job the server just sent where the page looks for it. */
export function rememberJob(queryClient: QueryClient, job: ImportJob): void {
  queryClient.setQueryData<ImportJob>(importKeys.job(job.id), job)
  queryClient.setQueryData<ImportJob[]>(importKeys.jobs, (list) => list === undefined ? list
    : list.some((j) => j.id === job.id) ? list.map((j) => (j.id === job.id ? job : j)) : [job, ...list])
}

/** One import. Polls each second only while something is going on; a lost session ends the polling. */
export function useJob(id: number | null) {
  const queryClient = useQueryClient()
  const query = useQuery({
    queryKey: importKeys.job(id ?? -1),
    enabled: id !== null,
    queryFn: () => loadJob(id as number),
    staleTime: 0,
    refetchInterval: (q) => (!isSessionLost(q.state.error) && isMoving(q.state.data) ? POLL_MS : false),
  })
  const job = query.data
  const wasMoving = useRef(false)
  useEffect(() => {
    if (job === undefined) return
    const moving = isMoving(job)
    if (wasMoving.current && !moving) {
      // It just ended. The list may still say "running"; the page must not go back to that.
      rememberJob(queryClient, job)
      for (const key of [importKeys.jobs, ['session'], ['notices'], ['home']]) {
        void queryClient.invalidateQueries({ queryKey: key })
      }
    }
    wasMoving.current = moving
  }, [job, queryClient])
  return query
}

// --- writing ---
/** Refetches everything on the Import page, plus what the toolbar shows. */
function useInvalidateAll() {
  const queryClient = useQueryClient()
  return () => Promise.all([
    queryClient.invalidateQueries({ queryKey: importKeys.all }),
    queryClient.invalidateQueries({ queryKey: ['session'] }),
    queryClient.invalidateQueries({ queryKey: ['notices'] }),
  ])
}

export function useStartImport() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: ImportBody) => api.post('/api/imports', body),
    onSuccess: (out) => rememberJob(queryClient, out.job),
  })
}

export function useRetryImport() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (jobId: number) => api.post('/api/imports/{job_id}/retry', undefined, { params: { job_id: jobId } }),
    onSuccess: (job) => rememberJob(queryClient, job),
  })
}

export function useStopImport() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => api.post('/api/import/stop'),
    onSettled: () => queryClient.invalidateQueries({ queryKey: importKeys.all }),
  })
}

/** Stop lost a race with the end of the task: refetch and say nothing. */
export function isStopRace(e: unknown): boolean {
  return e instanceof ApiError && e.status === 409 && (e.code === 'nothing_running' || e.code === 'not_stoppable')
}

export function useRecheck() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: (batchId: number) =>
      api.post('/api/import/batches/{batch_id}/recheck', undefined, { params: { batch_id: batchId } }),
    onSuccess: invalidate,
  })
}

export function useBackup() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: (v: { batchId: number; backupId: string }) =>
      api.post('/api/import/batches/{batch_id}/backup', { backup_id: v.backupId },
        { params: { batch_id: v.batchId } }),
    onSuccess: invalidate,
  })
}

export function useAcknowledge() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: (v: { batchId: number; reason: string }) =>
      api.post('/api/import/batches/{batch_id}/acknowledge', { reason: v.reason },
        { params: { batch_id: v.batchId } }),
    onSuccess: invalidate,
  })
}

// --- what a job says ---
export type Outcome = 'queued' | 'running' | 'complete' | 'partial' | 'failed' | 'cancelled'
/** "complete" is claimed only when the server's own summary says that no file was left behind. */
export function outcomeOf(j: ImportJob): Outcome {
  if (j.state !== 'done') return j.state
  return j.summary !== null && !j.summary.partial ? 'complete' : 'partial'
}
export const OUTCOME_KEY: Record<Outcome, CopyKey> = {
  queued: 'import.status_queued', running: 'import.status_running', complete: 'import.status_complete',
  partial: 'import.status_partial', failed: 'import.status_failed', cancelled: 'import.status_interrupted',
}

export const stepOf = (j: ImportJob, name: StepName): ImportStep =>
  j.steps.find((s) => s.name === name) ?? { name, state: 'pending' }

/** Stop is offered only when the server says it can be stopped. */
export const canStop = (j: ImportJob): boolean => j.can_stop === true

/** Unknown counts as "yes": a partial import is never treated as reviewed without proof. */
export const needsAcknowledgement = (j: ImportJob): boolean =>
  j.needs_acknowledgement ?? outcomeOf(j) === 'partial'

/** The source held no photo or video at all (other files may have been there). */
export const isEmptyImport = (j: ImportJob): boolean =>
  j.summary !== null && !j.summary.partial && j.summary.copied + j.summary.already_had + j.summary.problems === 0

/** Problem files. The list is cut by the server, so the summary's own count wins when it is higher. */
export function problemsTotal(j: ImportJob): number {
  const counted = j.summary !== null ? j.summary.problems + j.summary.not_processed : stepOf(j, 'copy').problems ?? 0
  return Math.max(counted, j.problems.length)
}

/** 0 for no files, never NaN, and always within 0..100. */
export function percent(done: number, total: number): number {
  if (!Number.isFinite(done) || !Number.isFinite(total) || total <= 0) return 0
  return Math.min(100, Math.max(0, Math.round((done / total) * 100)))
}

const PROBLEM: Record<string, CopyKey> = {
  hash_mismatch: 'import.problem_hash_mismatch',
  copy_failed: 'import.problem_copy_failed',
  source_changed: 'import.problem_source_changed',
  source_unreadable: 'import.problem_source_unreadable',
  not_analysed: 'import.problem_not_analysed',
  file_missing: 'import.problem_file_missing',
  original_missing: 'import.problem_original_missing',
  original_changed: 'import.problem_original_changed',
  disk_full: 'import.problem_disk_full',
  folder_unreadable: 'import.problem_folder_unreadable',
}
/** The server's note is "code" or "code (ErrorType)"; anything else in it is never used or shown. */
export function problemCode(error: string): string | null {
  if (error === 'file no longer present on source') return 'file_missing'
  return /^([a-z_]+)(?: \(\w+\))?$/.exec(error)?.[1] ?? null
}
/** Plain sentence for a problem file: its code if known, else its state, else a generic line. */
export const describeProblem = (state: string, error = ''): CopyKey =>
  PROBLEM[problemCode(error) ?? ''] ?? PROBLEM[state] ?? 'import.problem_unknown'

const HEADLINE: Record<string, CopyKey> = {
  hash_mismatch: 'import.headline_hash_mismatch',
  copy_failed: 'import.headline_copy_failed',
  source_changed: 'import.headline_source_changed',
  source_unreadable: 'import.headline_source_unreadable',
  not_analysed: 'import.headline_not_analysed',
  original_missing: 'import.headline_original_missing',
  original_changed: 'import.headline_original_changed',
}
export const headlineFor = (state: string, error = ''): CopyKey =>
  HEADLINE[problemCode(error) ?? ''] ?? HEADLINE[state] ?? 'import.headline_other'

const STATE_LABEL: Record<string, CopyKey> = {
  copy_failed: 'import.state_copy_failed', hash_mismatch: 'import.state_hash_mismatch',
  source_changed: 'import.state_source_changed', source_unreadable: 'import.state_source_unreadable',
  not_analysed: 'import.state_not_analysed',
}
export const stateLabel = (state: string): CopyKey => STATE_LABEL[state] ?? 'import.state_other'

/** Why a failed import ended, from the step that failed. The server's own text is not shown. */
export function describeFailure(j: ImportJob): CopyKey {
  const failed = j.steps.find((s) => s.state === 'failed')?.name
  if (failed === 'copy') return 'import.fail_copy'
  if (failed === 'analyse') return 'import.fail_analyse'
  if (failed === 'group') return 'import.fail_group'
  return 'import.fail_unexpected'
}

const API_ERROR: Record<string, CopyKey> = {
  import_running: 'import.err_import_running',
  nothing_running: 'import.err_nothing_running',
  not_stoppable: 'import.err_nothing_running',
  not_yours: 'import.err_not_yours',
  not_acknowledgeable: 'import.err_not_acknowledgeable',
  nothing_to_retry: 'import.err_nothing_to_retry',
  unknown_source: 'import.err_unknown_source',
  outside_allowed_roots: 'import.err_outside_allowed_roots',
  import_off: 'import.err_import_off',
  overlaps_source: 'import.err_overlaps_source',
  overlaps_project: 'import.err_overlaps_project',
  forbidden: 'import.err_forbidden',
  not_found: 'import.err_not_found',
  network_error: 'import.err_network',
}
/** Plain message for a failed request. Never shows the server's own text. */
export function describeApiError(e: unknown): CopyKey {
  if (!(e instanceof ApiError)) return 'import.err_unexpected'
  const byCode = API_ERROR[e.code]
  if (byCode) return byCode
  if (e.status === 403) return 'import.err_forbidden'
  if (e.status === 404) return 'import.err_not_found'
  return 'import.err_unexpected'
}

const SECOND_REASON: Record<string, CopyKey> = {
  target_gone: 'import.second_reason_target_gone',
  target_overlaps: 'import.second_reason_target_overlaps',
  target_link: 'import.second_reason_target_link',
  target_full: 'import.second_reason_target_full',
  copy_failed: 'import.second_reason_copy_failed',
  stopped: 'import.second_reason_stopped',
}
/** Plain sentence for why a second copy was not made; null when none was asked for or nothing to say. */
export function describeSecondCopyReason(code: string | null): CopyKey | null {
  if (code === null || code === 'not_requested') return null
  return SECOND_REASON[code] ?? 'import.second_reason_unknown'
}
