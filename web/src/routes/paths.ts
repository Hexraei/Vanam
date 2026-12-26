export const KNOWN_PATHS = [
  '/', '/login', '/import', '/import/settings', '/visits', '/review', '/archive', '/reports',
  '/model-checks', '/history', '/cameras', '/field-guide', '/invite',
  '/reports/camtrap',
] as const

/** One earlier import: digits only, so no other text can ride along in a redirect target. */
const JOB_PATH = /^\/import\/jobs\/\d{1,9}$/

/** One saved report, by the id the server made. */
const REPORT_PATH = /^\/reports\/saved\/(?:range|camtrap)-\d{8}T\d{6}-\d{6}$/

/** Only exact in-app route paths (never /login itself) are acceptable redirect targets. */
export function isKnownPath(p: unknown): p is string {
  return typeof p === 'string' && p !== '/login' && ((KNOWN_PATHS as readonly string[]).includes(p) || JOB_PATH.test(p)
    || REPORT_PATH.test(p))
}
