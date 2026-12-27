import { useEffect, useRef } from 'react'
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError, api, isSessionLost } from '../api/client'
import type { Role, VisitRow, VisitSuggestion, VisitsBatch, VisitsBatchesOut, VisitsShow } from '../api/types'
import { formatNumber } from '../home/format'
import { t, tCount, type CopyKey } from '../i18n'

export const POLL_MS = 1000
const PAGE = 50
const visitsKeys = {
  all: ['visits'] as const,
  batches: ['visits', 'batches'] as const,
  list: (batchId: number, show: VisitsShow) => ['visits', 'list', batchId, show] as const,
  one: (eventId: number) => ['visits', 'one', eventId] as const,
}

/** The server checks again; this only decides what to show. */
export const canPrepare = (role: Role): boolean => role !== 'protection'
export const isRunning = (b: VisitsBatch): boolean => b.blocked === 'running'
const running = (out: VisitsBatchesOut | undefined): boolean => out?.batches.some(isRunning) ?? false

/** Every import and its state. Polls only while one is being prepared; a lost session ends that. */
export function useBatches() {
  const queryClient = useQueryClient()
  const query = useQuery({
    queryKey: visitsKeys.batches, queryFn: () => api.get('/api/visits/batches'), staleTime: 0,
    refetchInterval: (q) => (!isSessionLost(q.state.error) && running(q.state.data) ? POLL_MS : false),
  })
  const moving = running(query.data)
  const was = useRef(false)
  useEffect(() => {
    if (was.current && !moving) {
      for (const key of [['visits', 'list'], ['visits', 'one'], ['import'], ['session'], ['notices'], ['home']]) {
        void queryClient.invalidateQueries({ queryKey: key })
      }
    }
    was.current = moving
  }, [moving, queryClient])
  return query
}

export function useVisits(batchId: number, show: VisitsShow) {
  return useInfiniteQuery({
    queryKey: visitsKeys.list(batchId, show),
    queryFn: ({ pageParam }) =>
      api.get('/api/visits', { query: { batch_id: batchId, show, limit: PAGE, offset: pageParam } }),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const got = pages.reduce((n, p) => n + p.rows.length, 0)
      return last.rows.length > 0 && got < last.total ? got : undefined
    },
    staleTime: 0,
  })
}

export function useVisit(eventId: number) {
  return useQuery({
    queryKey: visitsKeys.one(eventId),
    queryFn: () => api.get('/api/visits/{event_id}', { params: { event_id: eventId } }),
  })
}

export function usePrepare() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (batchId: number) =>
      api.post('/api/visits/batches/{batch_id}/prepare', undefined, { params: { batch_id: batchId } }),
    // Also after a refusal: something else may have changed since the page was loaded. The list too:
    // a job that is done before the batches are read again is never seen running.
    onSettled: () => queryClient.invalidateQueries({ queryKey: visitsKeys.all }),
  })
}

const PREPARE_ERROR: Record<string, CopyKey> = {
  running: 'visits.err_running', nothing_to_prepare: 'visits.err_nothing', copy_unfinished: 'visits.copy_title',
  settings_missing: 'visits.settings_title', network_error: 'visits.err_network', forbidden: 'visits.err_forbidden',
}
/** Plain message for a failed request; the server's own text is never shown. */
export function describeError(e: unknown): CopyKey {
  if (!(e instanceof ApiError)) return 'visits.err_unexpected'
  if (e.status === 404) return 'visits.unknown_import'
  return PREPARE_ERROR[e.code] ?? 'visits.err_unexpected'
}

// words
export const visitNumber = (n: number): string => String(n).padStart(2, '0')
/** "06:12:13" from the project's own wall clock, as the server wrote it. */
export const clockOf = (local: string | null): string | null => /T(\d{2}:\d{2}:\d{2})/.exec(local ?? '')?.[1] ?? null

export const labelName = ({ label }: VisitSuggestion): string => {
  const name = label.common ?? label.scientific ?? label.key
  return name.charAt(0).toUpperCase() + name.slice(1)
}
export const score = (n: number): string => n.toFixed(2)

export function kindOf(v: VisitRow): string {
  if (v.videos > 0) return t(v.photos > 0 ? 'visits.mixed' : 'visits.video')
  return v.photos > 1 ? t('visits.burst', { n: formatNumber(v.photos) }) : t('visits.single')
}
export function filesOf(v: VisitRow): string {
  const parts = []
  if (v.photos > 0) parts.push(tCount('visits.photos', v.photos, { n: formatNumber(v.photos) }))
  if (v.videos > 0) parts.push(tCount('visits.videos', v.videos, { n: formatNumber(v.videos) }))
  return parts.join(', ')
}
/** What the models found, and always what they did not look at. */
export function findingsOf(v: VisitRow): string[] {
  const out: string[] = []
  if (v.has_person) out.push(t('visits.found_person'))
  if (v.has_vehicle) out.push(t('visits.found_vehicle'))
  if (v.animal) out.push(t('visits.found_animal'))
  if (v.no_animal) out.push(t('visits.no_animal'))
  if (v.unchecked > 0) out.push(tCount('visits.unchecked', v.unchecked, { n: formatNumber(v.unchecked) }))
  return out
}
