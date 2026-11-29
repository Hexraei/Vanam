import { useQuery } from '@tanstack/react-query'
import { ApiError, api, setCsrf } from './client'
import type { Catalog, EventDetail, Lang, QueueRow, QueueState, Session, Status } from './types'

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

export function useQueue(state: QueueState, camera?: string) {
  const params = new URLSearchParams({ state })
  if (camera) params.set('camera', camera)
  return useQuery({
    queryKey: ['queue', state, camera ?? null],
    queryFn: () => api.get<QueueRow[]>(`/api/queue?${params}`),
  })
}

export function useEvent(id: number, mode: 'review' | 'second_review') {
  return useQuery({
    queryKey: ['event', id, mode],
    queryFn: () => api.get<EventDetail>(`/api/events/${id}${mode === 'review' ? '' : `?mode=${mode}`}`),
    retry: false,
  })
}
