import { useCallback, useEffect } from 'react'
import { useInfiniteQuery, useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError, api } from '../api/client'
import type { EventDetail, LabelView, QueueSort, QueueState, TriageKind } from '../api/types'
import { formatStamp, toLocal } from '../home/format'
import { t, type CopyKey } from '../i18n'

export type Mode = EventDetail['mode']
const QUEUE_PAGE = 200
const GRID_PAGE = 60

/** The server's names are in lower case. For display only: what is saved is the `key` or `raw`. */
const capital = (s: string): string => s.charAt(0).toUpperCase() + s.slice(1)
export const scientificName = capital
export const labelName = (l: LabelView): string => capital(l.common ?? l.scientific ?? l.raw)
export const cameraName = (code: string | null): string => code ?? t('review.no_camera')
export const timeText = (utc: string | null): string =>
  (utc === null ? null : formatStamp(toLocal(utc))) ?? t('home.time_unknown')

const withCamera = (path: string, camera: string | null) =>
  camera === null ? path : `${path}?${new URLSearchParams({ camera })}`
export const queuePath = (camera: string | null) => withCamera('/review', camera)
export const eventPath = (id: number, mode: Mode, camera: string | null) =>
  withCamera(mode === 'review' ? `/review/${id}` : `/review/second/${id}`, camera)

const ERRORS: Record<string, CopyKey> = {
  decision_changed: 'review.err_decision_changed', undo_changed: 'review.err_undo_changed',
  no_images: 'review.err_no_images', wrong_and_answer: 'review.err_wrong_and_answer',
  second_review_done: 'review.err_second_review_done', event_unknown: 'review.event_unknown',
  network_error: 'review.err_network',
}
/** A decision on an event the caller may not open is refused with 404, the same as an unknown id. */
export const describeDecisionError = (e: unknown): CopyKey =>
  e instanceof ApiError && e.status === 404 ? 'review.err_not_available' : describeError(e)
export const describeError = (e: unknown): CopyKey =>
  (e instanceof ApiError ? ERRORS[e.code] : undefined) ?? 'review.err_unexpected'

export function useQueue(state: QueueState, camera: string | null, sort: QueueSort = 'default') {
  return useInfiniteQuery({
    queryKey: ['queue', state, camera, sort],
    queryFn: ({ pageParam }) => api.get('/api/queue', { query: { state, camera, limit: QUEUE_PAGE, offset: pageParam, ...(sort === 'default' ? {} : { sort }) } }),
    initialPageParam: 0,
    getNextPageParam: (last, all) => last.length < QUEUE_PAGE ? undefined : all.length * QUEUE_PAGE,
  })
}
export const useSecondReviewWaiting = () => useQuery({
  queryKey: ['queue', 'second_review', 'any'],
  queryFn: () => api.get('/api/queue', { query: { state: 'second_review', limit: 1 } }),
}).data?.length === 1
/** Events by state for this role; `restricted_waiting` is null when the role may not know it. */
export const useQueueCounts = (camera: string | null) => useQuery({
  queryKey: ['queue', 'counts', camera], queryFn: () => api.get('/api/queue/counts', { query: { camera } }),
})
export const useHistory = (id: number, enabled: boolean) => useQuery({
  queryKey: ['event', id, 'history'], enabled,
  queryFn: () => api.get('/api/events/{event_id}/history', { params: { event_id: id } }),
  retry: false,
})
export const useQueueCameras = () => useQuery({
  queryKey: ['queue', 'cameras'], queryFn: () => api.get('/api/queue/cameras'),
})
export const useGridSummary = () => useQuery({
  queryKey: ['triage', 'summary'], queryFn: () => api.get('/api/triage'),
})
export const useGridPage = (kind: TriageKind, label: string | null) => useQuery({
  queryKey: ['triage', kind, label],
  queryFn: () => api.get('/api/triage/events', { query: { kind, label, limit: GRID_PAGE } }),
})

const eventQuery = (id: number, mode: Mode, camera: string | null) => ({
  queryKey: ['event', id, mode, camera],
  queryFn: () => api.get('/api/events/{event_id}', { params: { event_id: id }, query: { mode, camera } }),
})
/** One event; the next one is loaded ahead, so that moving on after a decision is immediate. */
export function useEvent(id: number, mode: Mode, camera: string | null) {
  const queryClient = useQueryClient()
  const event = useQuery(eventQuery(id, mode, camera))
  const next = event.data?.next_event_id ?? null
  useEffect(() => {
    if (next !== null) void queryClient.prefetchQuery(eventQuery(next, mode, camera))
  }, [queryClient, next, mode, camera])
  return event
}

/** After any decision or undo: lists, counts, grids and events are all read again when next shown. */
export function useRefreshReview() {
  const queryClient = useQueryClient()
  return useCallback(() => {
    for (const key of ['queue', 'triage', 'event', 'session']) {
      void queryClient.invalidateQueries({ queryKey: [key] })
    }
  }, [queryClient])
}
