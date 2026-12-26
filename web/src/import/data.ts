import { useEffect, useRef } from 'react'
import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { ApiError, api } from '../api/client'
import type { components } from '../api/schema'
import type { CopyKey } from '../i18n'

type S = components['schemas']
export type ImportOptions = S['ImportOptions']
export type ImportStatus = S['ImportStatus']
export type ImportState = ImportStatus['status']
export type BatchesOut = S['BatchesOut']
export type BatchRow = S['BatchRow']
export type SourceOut = S['SourceOut']
export type Problem = S['Problem']
export type ProblemState = Problem['state']
export type SecondCopy = S['SecondCopy']
export type StartIn = S['StartIn']
export type StartOut = Awaited<ReturnType<typeof startImportCall>>
const startImportCall = (body: StartIn) => api.post('/api/import', body)

export const POLL_MS = 1000
export const importKeys = {
  all: ['import'] as const,
  batch: (id: number) => ['import', 'batch', id] as const,
  options: ['import', 'options'] as const,
  current: ['import', 'current'] as const,
  batches: ['import', 'batches'] as const,
}

/** States after which nothing more happens on its own; polling stops. */
export const TERMINAL: ReadonlyArray<ImportState> = ['none', 'complete', 'partial', 'interrupted', 'failed']

export function useImportOptions() {
  return useQuery({ queryKey: importKeys.options, queryFn: () => api.get('/api/import/options'), staleTime: 0 })
}

/** True when `s` has nothing more to do on its own. */
export const isTerminal = (s: ImportStatus | undefined): boolean => s !== undefined && TERMINAL.includes(s.status)

/** What a just-started import is waiting for: the id the server returned and the status seen at that moment. */
export interface Awaiting {
  batchId: number | null
  baseline: ImportStatus | undefined
}

/** True when `s` is the finished result of the import described by `a` (not an older one). */
export function isMine(a: Awaiting, s: ImportStatus | undefined): boolean {
  if (!s || s.status === 'none' || s.status === 'running' || s.batch_id === null) return false
  const base = a.baseline
  const sameAsBase = base !== undefined && base.batch_id === s.batch_id && base.status === s.status
    && base.finished_at === s.finished_at && base.done === s.done
  if (sameAsBase) return false
  return a.batchId !== null ? s.batch_id === a.batchId : base?.batch_id !== s.batch_id
}

/**
 * The running or latest import. Polls every second only while it is running, or while a import
 * just started has not shown its result yet: a terminal state, a 401 (the session ended) or an
 * idle page makes no further requests, and focus never refetches.
 */
export function useImportCurrent(awaiting: Awaiting | null = null) {
  const queryClient = useQueryClient()
  const query = useQuery({
    queryKey: importKeys.current,
    queryFn: () => api.get('/api/import/current'),
    refetchOnWindowFocus: false,
    refetchInterval: (q) => {
      if (q.state.error instanceof ApiError && q.state.error.status === 401) return false
      if (q.state.data?.status === 'running') return POLL_MS
      return awaiting !== null && !isMine(awaiting, q.state.data) ? POLL_MS : false
    },
  })
  const status = query.data?.status
  const previous = useRef<ImportState | undefined>(undefined)
  useEffect(() => {
    // A run that just ended (also one that went from none to done between two polls) changes the
    // history, the options, and the notices.
    if (previous.current !== undefined && previous.current !== status && status !== undefined && status !== 'running') {
      void queryClient.invalidateQueries({ queryKey: importKeys.batches })
      void queryClient.invalidateQueries({ queryKey: importKeys.options })
      void queryClient.invalidateQueries({ queryKey: ['session'] })
      void queryClient.invalidateQueries({ queryKey: ['notices'] })
    }
    previous.current = status
  }, [status, queryClient])
  return query
}

/** One batch by id. Polls only while that batch is running. */
export function useImportBatch(id: number | null, awaiting: Awaiting | null = null) {
  return useQuery({
    queryKey: importKeys.batch(id ?? -1),
    enabled: id !== null,
    queryFn: () => api.get('/api/import/batches/{batch_id}', { params: { batch_id: id as number } }),
    refetchOnWindowFocus: false,
    refetchInterval: (q) => {
      if (q.state.error instanceof ApiError && q.state.error.status === 401) return false
      if (q.state.data?.status === 'running') return POLL_MS
      return awaiting !== null && !isMine(awaiting, q.state.data) ? POLL_MS : false
    },
  })
}

export function useBatches() {
  return useQuery({ queryKey: importKeys.batches, queryFn: () => api.get('/api/import/batches') })
}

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
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: (body: StartIn) => startImportCall(body),
    onSuccess: invalidate,
  })
}

export function useStopImport() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => api.post('/api/import/stop'),
    onSettled: () => queryClient.invalidateQueries({ queryKey: importKeys.current }),
  })
}

/** Stop lost a race with the end of the task: refetch and say nothing. */
export function isStopRace(e: unknown): boolean {
  return e instanceof ApiError && e.status === 409 && (e.code === 'nothing_running' || e.code === 'not_stoppable')
}

type Stoppable = ImportStatus & { can_stop?: boolean | null }
/** Stop is offered only when the server says so; older servers: an import in its scanning or copying step. */
export function canStop(s: ImportStatus): boolean {
  const flag = (s as Stoppable).can_stop
  if (typeof flag === 'boolean') return flag
  return s.status === 'running' && (s.kind ?? 'import') === 'import' && (s.phase === 'scanning' || s.phase === 'copying')
}

// The second copy chosen at Start, kept per batch so Retry can send it again.
const choiceKey = (batchId: number) => ['import-backup-choice', batchId] as const
export function rememberBackup(queryClient: QueryClient, batchId: number | null, backupId: string | null) {
  if (batchId === null) return
  queryClient.setQueryDefaults(['import-backup-choice'], { gcTime: Infinity, staleTime: Infinity })
  queryClient.setQueryData<string | null>(choiceKey(batchId), backupId)
}
/** undefined: never recorded in this tab; null: recorded as "no second copy". */
export function rememberedBackup(queryClient: QueryClient, batchId: number | null): string | null | undefined {
  return batchId === null ? undefined : queryClient.getQueryData<string | null>(choiceKey(batchId))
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

/** 0 for no files, never NaN, and always within 0..100. */
export function percent(done: number, total: number): number {
  if (!Number.isFinite(done) || !Number.isFinite(total) || total <= 0) return 0
  return Math.min(100, Math.max(0, Math.round((done / total) * 100)))
}

const PROBLEM_BY_CODE: Record<string, CopyKey> = {
  hash_mismatch: 'import.problem_hash_mismatch',
  copy_failed: 'import.problem_copy_failed',
  source_changed: 'import.problem_source_changed',
  source_unreadable: 'import.problem_source_unreadable',
  file_missing: 'import.problem_file_missing',
  link_not_followed: 'import.problem_link_not_followed',
  original_missing: 'import.problem_original_missing',
  original_changed: 'import.problem_original_changed',
  disk_full: 'import.problem_disk_full',
  folder_unreadable: 'import.problem_folder_unreadable',
  not_a_regular_file: 'import.problem_not_a_regular_file',
}
const PROBLEM_BY_STATE: Record<ProblemState, CopyKey> = {
  hash_mismatch: 'import.problem_hash_mismatch',
  copy_failed: 'import.problem_copy_failed',
  source_changed: 'import.problem_source_changed',
  source_unreadable: 'import.problem_source_unreadable',
  skipped_type: 'import.problem_link_not_followed',
}

/** Plain sentence for a problem file: its code if known, else its state, else a generic line. */
export function describeProblem(code: string, state?: ProblemState): CopyKey {
  return PROBLEM_BY_CODE[code] ?? (state ? PROBLEM_BY_STATE[state] : undefined) ?? 'import.problem_unknown'
}

const HEADLINE: Record<string, CopyKey> = {
  hash_mismatch: 'import.headline_hash_mismatch',
  copy_failed: 'import.headline_copy_failed',
  source_changed: 'import.headline_source_changed',
  source_unreadable: 'import.headline_source_unreadable',
  skipped_type: 'import.headline_skipped_type',
}
const HEADLINE_BY_CODE: Record<string, CopyKey> = {
  original_missing: 'import.headline_original_missing',
  original_changed: 'import.headline_original_changed',
  not_a_regular_file: 'import.headline_not_a_regular_file',
}
/** Headline for the first problem: its code if known, else its state, else a plain generic line. */
export const headlineFor = (state: string, code?: string): CopyKey =>
  (code !== undefined ? HEADLINE_BY_CODE[code] : undefined) ?? HEADLINE[state] ?? 'import.headline_other'

/** True for batches that ended with something to review and were already acknowledged: Retry starts a new import. */
export const isAcknowledged = (s: ImportStatus): boolean =>
  (s.status === 'partial' || s.status === 'interrupted' || s.status === 'failed')
  && s.batch_id !== null && !s.needs_acknowledgement

const API_ERROR: Record<string, CopyKey> = {
  import_running: 'import.err_import_running',
  project_busy: 'import.err_project_busy',
  nothing_running: 'import.err_nothing_running',
  not_acknowledgeable: 'import.err_not_acknowledgeable',
  unknown_source: 'import.err_unknown_source',
  outside_allowed_roots: 'import.err_outside_allowed_roots',
  overlaps_project: 'import.err_overlaps_project',
  unknown_camera: 'import.err_unknown_camera',
  import_failed: 'import.err_import_failed',
  camera_conflict: 'import.err_camera_conflict',
  overlaps_source: 'import.err_overlaps_source',
  not_stoppable: 'import.err_nothing_running',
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
  if (e.status === 0) return 'import.err_network'
  return 'import.err_unexpected'
}

const FAIL: Record<string, CopyKey> = {
  stopped: 'import.fail_stopped',
  server_stopped: 'import.fail_server_stopped',
  card_removed: 'import.fail_card_removed',
  disk_full: 'import.fail_disk_full',
  disk_read_only: 'import.fail_disk_read_only',
}
/** Plain sentence for `last_error_code` of a failed or stopped import. */
export function describeFailure(code: string | null): CopyKey {
  return (code !== null ? FAIL[code] : undefined) ?? 'import.fail_unexpected'
}

const STATE_LABEL: Record<string, CopyKey> = {
  copied_verified: 'import.state_copied_verified', duplicate: 'import.state_duplicate',
  pending: 'import.state_pending', seen: 'import.state_pending', hashed: 'import.state_pending', copying: 'import.state_copying',
  copy_failed: 'import.state_copy_failed', hash_mismatch: 'import.state_hash_mismatch',
  source_changed: 'import.state_source_changed', source_unreadable: 'import.state_source_unreadable',
  skipped_type: 'import.state_skipped_type',
}
/** The chosen source's own name (never the batch label, which `source_label` may carry). */
export function sourceName(status: ImportStatus, sources: SourceOut[]): string | null {
  return sources.find((s) => s.id === status.source_id)?.label ?? null
}
export const stateLabel = (state: string): CopyKey => STATE_LABEL[state] ?? 'import.state_other'

const SECOND_REASON: Record<string, CopyKey> = {
  target_gone: 'import.second_reason_target_gone',
  project_busy: 'import.second_reason_project_busy',
  target_overlaps: 'import.second_reason_target_overlaps',
  target_link: 'import.second_reason_target_link',
  target_full: 'import.second_reason_target_full',
  stopped: 'import.second_reason_stopped',
}
/** Plain sentence for why a second copy was not made; null when none was asked for or nothing to say. */
export function describeSecondCopyReason(code: string | null): CopyKey | null {
  if (code === null || code === 'not_requested') return null
  return SECOND_REASON[code] ?? 'import.second_reason_unknown'
}
