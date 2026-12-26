import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError, api } from '../api/client'
import type { ReportKind, ReportRow, Role } from '../api/types'
import type { CopyKey } from '../i18n'

/** Same roles as the server's REPORT_ROLES, which checks again; this only decides what to show. */
export const canUseReports = (role: Role): boolean => role === 'range_officer' || role === 'admin'

export const reportKeys = {
  list: ['reports', 'list'] as const,
  preview: (kind: ReportKind) => ['reports', 'preview', kind] as const,
  one: (id: string) => ['reports', 'one', id] as const,
}
const REPORT_ID = /^(range|camtrap)-\d{8}T\d{6}-\d{6}$/
export const isReportId = (id: string | undefined): id is string => id !== undefined && REPORT_ID.test(id)

export function useReports() {
  return useQuery({
    queryKey: reportKeys.list, queryFn: () => api.get('/api/reports').then((r) => r.reports), staleTime: 0,
  })
}

/** What a report made now would say. Nothing is saved. */
export function usePreview(kind: ReportKind) {
  return useQuery({
    queryKey: reportKeys.preview(kind),
    queryFn: () => api.get('/api/reports/preview', { query: { kind } }), staleTime: 0, gcTime: 0,
  })
}

export function useReport(id: string) {
  return useQuery({
    queryKey: reportKeys.one(id),
    queryFn: () => api.get('/api/reports/{report_id}', { params: { report_id: id } }), staleTime: Infinity,
  })
}

export function useGenerate() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (kind: ReportKind) => api.post('/api/reports', { kind }),
    onSuccess: (made) => {
      queryClient.setQueryData(reportKeys.one(made.id), made)
      void queryClient.invalidateQueries({ queryKey: reportKeys.list })
    },
  })
}

/** Letters, digits, dot, dash and underscore only; never a path, never a hidden file. */
export function safeFileName(raw: string | null, fallback: string): string {
  const last = (raw ?? '').split(/[\\/]/).pop() ?? ''
  const name = last.replace(/[^A-Za-z0-9._-]/g, '_').replace(/^\.+/, '').slice(0, 120)
  return name === '' ? fallback : name
}

/** Fetches one file of a report with the session token and hands it to the browser to save. */
export function useDownload() {
  return useMutation({
    mutationFn: async ({ id, name }: { id: string; name: string }) => {
      const file = await api.download('/api/reports/{report_id}/files/{name}', { params: { report_id: id, name } })
      const url = URL.createObjectURL(file.blob)
      const a = document.createElement('a')
      a.href = url
      a.download = safeFileName(file.name, `${id}_${name}`)
      document.body.append(a)
      a.click()
      a.remove()
      setTimeout(() => URL.revokeObjectURL(url), 10_000)
    },
  })
}

const ERROR: Record<string, CopyKey> = {
  mock_only: 'reports.err_mock',
  not_grouped: 'reports.err_nothing_yet',
  not_analysed: 'reports.err_nothing_yet',
  reports_link: 'reports.err_link',
  not_found: 'reports.err_not_found',
  forbidden: 'reports.role_note',
  network_error: 'reports.err_network',
}
export function describeReportError(e: unknown): CopyKey {
  return (e instanceof ApiError ? ERROR[e.code] : undefined) ?? 'reports.err_unexpected'
}

export const LABEL_SECTION = 'detection events by label'
const SECTION: Record<string, CopyKey> = {
  'events marked empty': 'reports.section_empty',
  'events with no label': 'reports.section_no_label',
  'time-unknown events': 'reports.section_time_unknown',
}
/** The name of a line that is no species label; null when the server sent a section we do not know. */
export function sectionKey(row: ReportRow): CopyKey | null {
  if (row.section === 'person/vehicle events') {
    return row.label === 'person' ? 'reports.section_person' : row.label === 'vehicle' ? 'reports.section_vehicle' : null
  }
  return SECTION[row.section] ?? null
}

/** Events in a section over all cameras. Not for labels: one event can carry several. */
export const eventsIn = (rows: ReportRow[], section: string): number =>
  rows.filter((r) => r.section === section).reduce((n, r) => n + r.count, 0)
export const labelsIn = (rows: ReportRow[]): string[] =>
  [...new Set(rows.filter((r) => r.section === LABEL_SECTION).map((r) => r.label))]
