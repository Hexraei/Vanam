import type { BackupTarget, CardsOut, ImportJob, Role } from '../api/types'
import { EMPTY_HOME, SESSION, json, mockBackend, type Handler } from '../test/harness'
import { CARDS, statusFor } from './fixtures'

export const CAMERAS = [{ code: 'C01', name: 'Waterhole' }, { code: 'C02', name: null }].map((c, id) => ({
  ...c, id, lat: null, lon: null, band: 'none' as const, last_photo_local: null, time_quality: null,
}))

/** A backend for the Import page. `jobs` may be a function, for imports that move on between polls. */
export function importBackend(opts: {
  role?: Role
  cards?: CardsOut
  targets?: BackupTarget[]
  jobs?: ImportJob[] | (() => ImportJob[])
  extra?: Record<string, Handler>
} = {}) {
  const jobs = () => (typeof opts.jobs === 'function' ? opts.jobs() : opts.jobs ?? [])
  const routes: Record<string, Handler> = {
    'GET /api/status': () => json(200, { ...SESSION, user: { ...SESSION.user, role: opts.role ?? 'ranger' } }),
    'GET /api/home': () => json(200, { ...EMPTY_HOME, cameras: CAMERAS }),
    'GET /api/imports/cards': () => json(200, opts.cards ?? CARDS),
    'GET /api/imports': () => json(200, { jobs: jobs() }),
    'GET /api/import/backup-targets': () => json(200, opts.targets ?? []),
  }
  // The batch route answers from the job that owns the batch, as the real one answers from the database.
  for (const batch of [15, 16]) {
    routes[`GET /api/import/batches/${batch}`] = () => {
      const found = jobs().find((j) => j.batch_id === batch)
      return found ? json(200, statusFor(found)) : json(404, { detail: 'no such import', code: 'not_found' })
    }
  }
  for (const id of [5, 6, 7, 8]) {
    routes[`GET /api/imports/${id}`] = () => {
      const found = jobs().find((j) => j.id === id)
      return found ? json(200, found) : json(404, { detail: 'no such import' })
    }
  }
  return mockBackend({ ...routes, ...opts.extra })
}
export const bodyOf = (init: RequestInit | undefined): unknown => JSON.parse(String(init?.body))
export const posts = (b: ReturnType<typeof mockBackend>): Array<{ path: string; init: RequestInit }> =>
  b.fetch.mock.calls.filter((c) => (c[1] as RequestInit | undefined)?.method === 'POST')
    .map((c) => ({ path: String(c[0]), init: c[1] as RequestInit }))
