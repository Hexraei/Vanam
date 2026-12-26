import type { components } from '../api/schema'
import { SESSION, json, mockBackend, type Handler } from '../test/harness'
import { NONE, NO_BATCHES, options as makeOptions } from './fixtures'

type S = components['schemas']

/** A backend for the Import page; each piece may be a value or a function (for sequences). */
export function importBackend(opts: {
  options?: S['ImportOptions'] | (() => S['ImportOptions'])
  current?: S['ImportStatus'] | (() => S['ImportStatus'])
  batches?: S['BatchesOut']
  extra?: Record<string, Handler>
} = {}) {
  const pick = <T,>(v: T | (() => T)): T => (typeof v === 'function' ? (v as () => T)() : v)
  return mockBackend({
    'GET /api/session': () => json(200, SESSION),
    'GET /api/import/options': () => json(200, pick(opts.options ?? makeOptions())),
    'GET /api/import/current': () => json(200, pick(opts.current ?? NONE)),
    'GET /api/import/batches': () => json(200, opts.batches ?? NO_BATCHES),
    ...opts.extra,
  })
}
export const bodyOf = (init: RequestInit | undefined): unknown => JSON.parse(String(init?.body))
