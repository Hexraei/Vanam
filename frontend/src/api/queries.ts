import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError, api, setCsrf } from './client'
import type { Catalog, DetectedCard, EventDetail, ImportJob, Lang, QueueRow, QueueState,
  Session, Status, TriageKind, TriagePage, TriageSummary } from './types'

export function useSession() {
  return useQuery({
    queryKey: ['session'],
    queryFn: async (): Promise<Session | null> => {
      try {
        const s = await api.get<Session>('/api/session', { quiet401: true })
        setCsrf(s.csrf)
        return s
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null
        throw e
      }
    },
    staleTime: Infinity,
  })
}

export function useStatus(enabled = true) {
  return useQuery({
    queryKey: ['status'],
    queryFn: () => api.get<Status>('/api/status'),
    refetchInterval: 15_000,
    enabled,
  })
}

export function useCatalog(lang: Lang) {
  return useQuery({
    queryKey: ['i18n', lang],
    queryFn: () => api.get<Catalog>(`/api/i18n/${lang}`, { quiet401: true }),
    staleTime: Infinity,
  })
}

export function useQueue(state: QueueState, camera?: string, limit?: number) {
  const params = new URLSearchParams({ state })
  if (camera) params.set('camera', camera)
  if (limit) params.set('limit', String(limit))
  return useQuery({
    queryKey: ['queue', state, camera ?? null, limit ?? null],
    placeholderData: (prev) => prev,  // keep rows on screen while "Show more" loads
    queryFn: () => api.get<QueueRow[]>(`/api/queue?${params}`),
  })
}

/** Query string for an event in a mode, keeping the queue's camera filter. */
export function eventQuery(mode: 'review' | 'second_review', camera?: string | null): string {
  const params = new URLSearchParams()
  if (mode !== 'review') params.set('mode', mode)
  if (camera) params.set('camera', camera)
  const q = params.toString()
  return q ? `?${q}` : ''
}

export function useEvent(id: number, mode: 'review' | 'second_review', camera?: string | null) {
  return useQuery({
    queryKey: ['event', id, mode, camera ?? null],
    queryFn: () => api.get<EventDetail>(`/api/events/${id}${eventQuery(mode, camera)}`),
    retry: false,
  })
}

export const TRIAGE_PAGE = 60

/** One page of a triage grid (likely empty, or one species burst). */
export function useTriagePage(kind: TriageKind, label: string | null) {
  const params = new URLSearchParams({ kind, limit: String(TRIAGE_PAGE) })
  if (label) params.set('label', label)
  return useQuery({
    queryKey: ['triage', kind, label],
    queryFn: () => api.get<TriagePage>(`/api/triage/events?${params}`),
  })
}

export function useTriageSummary() {
  return useQuery({ queryKey: ['triage', 'summary'], queryFn: () => api.get<TriageSummary>('/api/triage') })
}

export function useQueueCameras() {
  return useQuery({ queryKey: ['queue', 'cameras'], queryFn: () => api.get<string[]>('/api/queue/cameras') })
}

export function useImports() {
  return useQuery({
    queryKey: ['imports'],
    queryFn: () => api.get<{ jobs: ImportJob[] }>('/api/imports').then((r) => r.jobs),
    refetchInterval: (q) =>
      (q.state.data ?? []).some((j) => j.state === 'queued' || j.state === 'running') ? 1500 : false,
  })
}

export function useDetectedCards() {
  return useQuery({
    queryKey: ['import-cards'],
    queryFn: () => api.get<{ cards: DetectedCard[] }>('/api/imports/cards').then((r) => r.cards),
  })
}

export function useSubmitImport() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: { source: string, camera?: string, label?: string }) =>
      api.send<{ job: ImportJob, created: boolean }>('POST', '/api/imports', body),
    onSuccess: () => client.invalidateQueries({ queryKey: ['imports'] }),
  })
}

export function useUploadImport() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (input: { files: File[], camera?: string, label?: string }) => {
      const form = new FormData()
      for (const file of input.files) form.append('files', file, file.name)
      if (input.camera) form.append('camera', input.camera)
      if (input.label) form.append('label', input.label)
      return api.upload<{ job: ImportJob, created: boolean, staged_files: number }>(
        '/api/imports/upload', form)
    },
    onSuccess: () => client.invalidateQueries({ queryKey: ['imports'] }),
  })
}

export function useRetryImport() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (jobId: number) => api.send<ImportJob>('POST', `/api/imports/${jobId}/retry`),
    onSuccess: () => client.invalidateQueries({ queryKey: ['imports'] }),
  })
}
