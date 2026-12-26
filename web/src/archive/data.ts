import { useEffect } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError, api } from '../api/client'
import type { ArchiveRef, ArchiveRow, AuditOut, AuditResult, Role } from '../api/types'
import { formatStamp, toLocal } from '../home/format'
import { t, type CopyKey } from '../i18n'

// --- who may do what (the server checks again; this only decides what to show) ---
export const canArchive = (role: Role): boolean => role !== 'protection'
export const canAudit = (role: Role): boolean => role === 'range_officer' || role === 'admin'

/** The server takes at most this many events in one request. */
export const MAX_BATCH = 200
export const PAGE = 60

const ALL = ['archive'] as const
const AUDIT = ['archive', 'audit'] as const

export const useCandidates = (offset: number) => useQuery({
  queryKey: ['archive', 'candidates', offset], staleTime: 0,
  queryFn: () => api.get('/api/archive/candidates', { query: { limit: PAGE, offset } }),
})
export const useArchived = (offset: number) => useQuery({
  queryKey: ['archive', 'events', offset], staleTime: 0,
  queryFn: () => api.get('/api/archive/events', { query: { limit: PAGE, offset } }),
})
export const usePolicy = () => useQuery({
  queryKey: ['archive', 'policy'], staleTime: 0, queryFn: () => api.get('/api/archive/policy'),
})
export const useAudit = (enabled: boolean) => useQuery({
  queryKey: AUDIT, staleTime: 0, enabled, queryFn: () => api.get('/api/archive/audit'),
})

/** After a change, the lists and the number waiting for review are read again. */
function useRefresh() {
  const queryClient = useQueryClient()
  return () => Promise.all([
    queryClient.invalidateQueries({ queryKey: ALL }),
    queryClient.invalidateQueries({ queryKey: ['session'] }),
  ])
}

export function useArchiveEvents() {
  const refresh = useRefresh()
  return useMutation({
    mutationFn: (ids: number[]) => api.post('/api/archive/events', { event_ids: ids }),
    onSettled: refresh,
  })
}

export function useRestore() {
  const refresh = useRefresh()
  return useMutation({
    mutationFn: (items: ArchiveRef[]) => api.post('/api/archive/restore', { items }),
    onSettled: refresh,
  })
}

function useAuditMutation<V>(send: (v: V) => Promise<AuditOut>) {
  const queryClient = useQueryClient()
  const refresh = useRefresh()
  return useMutation({
    mutationFn: send,
    onSuccess: (out) => queryClient.setQueryData(AUDIT, out),
    onSettled: refresh,
  })
}
export const useDraw = () => useAuditMutation<void>(() => api.post('/api/archive/audit'))
export const useAnswer = () => useAuditMutation<{ id: number; result: AuditResult }>((v) =>
  api.post('/api/archive/audit/{decision_id}/result', { result: v.result }, { params: { decision_id: v.id } }))

const ERROR: Record<string, CopyKey> = {
  candidates_changed: 'archive.err_changed', already_answered: 'archive.err_answered',
  audit_open: 'archive.err_open', nothing_to_draw: 'archive.draw_none',
  sample_size_not_set: 'archive.draw_size_unset', network_error: 'archive.err_network',
}
/** Plain message for a failed request. Never shows the server's own text. */
export function describeError(e: unknown): CopyKey {
  if (!(e instanceof ApiError)) return 'archive.err_unexpected'
  return ERROR[e.code] ?? (e.status === 403 ? 'archive.err_forbidden' : 'archive.err_unexpected')
}

export const stamp = (utc: string | null): string =>
  (utc && formatStamp(toLocal(utc))) || t('archive.time_unknown')

export const placeAndTime = (row: ArchiveRow): string =>
  `${row.camera ?? t('archive.no_camera')} / ${
    row.chips.includes('time_unknown_chip') ? t('archive.time_unknown') : stamp(row.start_utc)}`

/** The ends of an interval in percent, rounded outwards so that it is never shown narrower. */
export const lowPercent = (x: number): string => String(Math.floor(x * 1000 + 1e-9) / 10)
export const highPercent = (x: number): string => String(Math.ceil(x * 1000 - 1e-9) / 10)
export const exactPercent = (x: number): string => String(Number((x * 100).toPrecision(6)))

/** Single-key shortcuts, off while typing or with a modifier held. */
export function useShortcuts(keys: Record<string, (() => void) | undefined>): void {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey || e.repeat) return
      if (e.target instanceof HTMLElement
        && e.target.closest('input:not([type=checkbox]), textarea, select, [contenteditable]')) return
      const run = keys[e.key.toLowerCase()]
      if (!run) return
      e.preventDefault()
      run()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  })
}
