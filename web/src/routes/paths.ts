export const KNOWN_PATHS = [
  '/', '/login', '/import', '/import/settings', '/visits', '/review', '/review/grid', '/archive', '/reports',
  '/model-checks', '/history', '/cameras', '/field-guide', '/invite',
  '/model-checks/active',
  '/archive/list', '/archive/audit', '/archive/policy',
  '/reports/camtrap',
] as const

/** One earlier import: digits only, so no other text can ride along in a redirect target. */
const JOB_PATH = /^\/import\/jobs\/\d{1,9}$/
/** One detection event, in the normal or the second review. */
const EVENT_PATH = /^\/review\/(?:second\/)?\d{1,9}$/

/** One candidate model, on the same terms. */
const CANDIDATE_PATH = /^\/model-checks\/candidates\/\d{1,9}$/

/** One saved report, by the id the server made. */
const REPORT_PATH = /^\/reports\/saved\/(?:range|camtrap)-\d{8}T\d{6}-\d{6}$/

/** Only exact in-app route paths (never /login itself) are acceptable redirect targets. */
export function isKnownPath(p: unknown): p is string {
  return typeof p === 'string' && p !== '/login' && ((KNOWN_PATHS as readonly string[]).includes(p)
    || JOB_PATH.test(p) || EVENT_PATH.test(p) || CANDIDATE_PATH.test(p) || REPORT_PATH.test(p))
}
