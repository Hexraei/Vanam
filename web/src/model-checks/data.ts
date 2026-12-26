import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError, api } from '../api/client'
import type { CandidateModel, ComparisonResult, ModelName, ModelRole, Role } from '../api/types'
import { formatDay } from '../home/format'
import { t, type CopyKey } from '../i18n'

// --- who may do what (the server checks again; this only decides what to show) ---
export const canView = (role: Role): boolean => role === 'range_officer' || role === 'admin'
export const canActivate = (role: Role): boolean => role === 'admin'

const KEY = ['model-checks'] as const

export function useModelChecks(enabled: boolean) {
  return useQuery({ queryKey: KEY, queryFn: () => api.get('/api/model-checks'), staleTime: 0, enabled })
}

/** Either way the page is refetched: after a refusal it may be showing something out of date. */
export function useActivate() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (v: { candidateId: number; evaluationId: number }) =>
      api.post('/api/model-checks/candidates/{candidate_id}/activate', { evaluation_id: v.evaluationId },
        { params: { candidate_id: v.candidateId } }),
    onSettled: () => queryClient.invalidateQueries({ queryKey: KEY }),
  })
}

export function useRollback() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (v: { role: ModelRole; activeId: number }) =>
      api.post('/api/model-checks/rollback', { role: v.role, active_candidate_id: v.activeId }),
    onSettled: () => queryClient.invalidateQueries({ queryKey: KEY }),
  })
}

// --- wording ---
export const nameOf = (m: ModelName): string => t('model_checks.named', { name: m.name, version: m.version })
export const roleName = (r: ModelRole): string =>
  t(r === 'detector' ? 'model_checks.role_detector' : 'model_checks.role_classifier')
export const dayOf = (at: string | null): string => formatDay(at) ?? t('model_checks.date_unknown')

/** One decimal, like the design; a share of 0..1 becomes "93.0%". */
export const pct = (share: number): string => t('model_checks.percent', { n: (share * 100).toFixed(1) })
export const shareOf = (r: ComparisonResult): number => (r.events > 0 ? r.matched / r.events : 0)
export const intervalOf = (ci: readonly [number, number]): string =>
  t('model_checks.interval', { low: pct(ci[0]), high: pct(ci[1]) })
export const overlaps = (a: ComparisonResult, b: ComparisonResult): boolean =>
  a.ci95[0] <= b.ci95[1] && b.ci95[0] <= a.ci95[1]

/** The change in percentage points, with its sign in words the reader can check. */
export function pointsOf(from: ComparisonResult, to: ComparisonResult): string {
  const n = ((shareOf(to) - shareOf(from)) * 100).toFixed(1)
  if (Number(n) === 0) return t('model_checks.points_same')
  return n.startsWith('-') ? t('model_checks.points_down', { n: n.slice(1) }) : t('model_checks.points_up', { n })
}

const BLOCKER: Record<string, CopyKey> = {
  licence: 'model_checks.block_licence', package: 'model_checks.block_package',
  no_comparison: 'model_checks.block_no_comparison',
  comparison_withdrawn: 'model_checks.block_comparison_withdrawn',
  comparison_failed: 'model_checks.block_comparison_failed',
  comparison_untrusted: 'model_checks.block_comparison_untrusted',
  baseline_changed: 'model_checks.block_baseline_changed',
}
export const blockerTexts = (c: CandidateModel): string[] =>
  c.blockers.filter((b) => b !== 'active').map((b) => t(BLOCKER[b] ?? 'model_checks.blocked'))

const ERROR: Record<string, CopyKey> = {
  changed: 'model_checks.err_changed', baseline_changed: 'model_checks.err_changed',
  package_unusable: 'model_checks.err_package', comparison_stale: 'model_checks.err_stale',
  nothing_to_restore: 'model_checks.err_nothing', network_error: 'model_checks.err_network',
}
/** Plain message for a refused change. Never shows the server's own text. */
export function describeError(e: unknown): string {
  if (!(e instanceof ApiError)) return t('model_checks.err_unexpected')
  const known = ERROR[e.code]
  if (known) return t(known)
  if (e.status === 403) return t('model_checks.err_forbidden')
  return t(e.status === 409 ? 'model_checks.err_blocked' : 'model_checks.err_unexpected')
}
