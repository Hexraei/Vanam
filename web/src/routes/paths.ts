export const KNOWN_PATHS = [
  '/', '/login', '/import', '/import/settings', '/visits', '/review', '/archive', '/reports',
  '/model-checks', '/history', '/cameras', '/field-guide', '/invite',
] as const

/** One earlier import: digits only, so no other text can ride along in a redirect target. */
const BATCH_PATH = /^\/import\/batches\/\d{1,9}$/

/** Only exact in-app route paths (never /login itself) are acceptable redirect targets. */
export function isKnownPath(p: unknown): p is string {
  return typeof p === 'string' && p !== '/login' && ((KNOWN_PATHS as readonly string[]).includes(p) || BATCH_PATH.test(p))
}
