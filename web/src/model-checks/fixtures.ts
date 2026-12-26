import type { CandidateModel, ModelChecksOut, ModelComparison } from '../api/types'

// Invented numbers for tests only.
const result = (matched: number, low: number, high: number, missed = 0) =>
  ({ events: 500, matched, ci95: [low, high] as [number, number], labelled_events: 400, labelled_events_missed: missed })

export const COMPARISON: ModelComparison = {
  id: 7, at: '2026-05-02T10:00:00+05:30', test_set: 'frozen', passed: true, withdrawn: false, trusted: true,
  baseline: { id: 1, name: 'old-net', version: '1' },
  targets: { min_match: 0.9, max_drop: 0 },
  baseline_result: result(465, 0.904, 0.949, 6),
  candidate_result: result(474, 0.925, 0.964, 4),
  per_label: [{ label: 'Axis axis', found: 200, missed: 3, extra: 5 }],
}
export const CANDIDATE: CandidateModel = {
  id: 3, name: 'field-net', version: '2', role: 'classifier', active: false, licence_reviewed: true,
  registered_at: '2026-05-01T10:00:00+05:30', evaluation: COMPARISON, blockers: [],
}
export const BLOCKED: CandidateModel = {
  ...CANDIDATE, id: 2, name: 'slow-net', licence_reviewed: false,
  evaluation: { ...COMPARISON, id: 5, passed: false, candidate_result: result(460, 0.893, 0.940) },
  blockers: ['licence', 'comparison_failed'],
}
export const EMPTY: ModelChecksOut = {
  in_use: (['detector', 'classifier'] as const).map((role) => ({
    role, kind: 'mock' as const, candidate: null, previous: null, activated_at: null, activated_by: null,
    weights_configured: null, last_run: null,
  })),
  test_events: 0, candidates: [], calibration: { state: 'none' }, benchmarks: [], benchmarks_unreadable: 0,
  settings: {
    event_gap_seconds: null, split_buffer_hours: null, split_test_frozen: null, split_calibration: null,
    classify_min_conf: 0.1, archive_empty_max_conf: 0.1, placeholders_accepted: false,
  },
}
export const CHECKS: ModelChecksOut = { ...EMPTY, test_events: 500, candidates: [CANDIDATE, BLOCKED] }
/** field-net switched on, with old-net kept for going back. */
export const ACTIVE: ModelChecksOut = {
  ...CHECKS,
  in_use: [EMPTY.in_use[0], {
    ...EMPTY.in_use[1], kind: 'registered', candidate: { id: 3, name: 'field-net', version: '2' },
    previous: { id: 1, name: 'old-net', version: '1' }, activated_at: '2026-05-03T09:00:00+05:30', activated_by: 'Meena',
  }],
  candidates: [{ ...CANDIDATE, active: true, blockers: ['active'] }, BLOCKED],
}
