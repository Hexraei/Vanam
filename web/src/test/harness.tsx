import { useEffect } from 'react'
import { render } from '@testing-library/react'
import { QueryClient } from '@tanstack/react-query'
import { QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, useLocation, useNavigate } from 'react-router-dom'
import { vi } from 'vitest'
import type { LoginOut, Status, User } from '../api/types'
import { SessionProvider, useAuth } from '../auth/SessionProvider'
import { AppRoutes } from '../routes'
import { t } from '../i18n'
import { createQueryClient } from '../queryClient'
import { setToken } from '../api/token'

export const USER: User = { id: 1, name: 'Asha', role: 'ranger' }
/** What GET /api/status answers. */
export const SESSION: Status = { mock: true, pending: 0, project_name: 'Demo Reserve', user: USER }
/** The token a reloaded tab still holds, and the login response that hands out a new one. */
export const TOKEN = 'tab-token'
export const LOGIN: LoginOut = { user: USER, token: 'login-token' }

export function json(status: number, body?: unknown): Response {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}
export function apiError(status: number, code: string, message = 'x'): Response {
  return json(status, { error: { code, message } })
}
/** The import actions' refusal: a fixed sentence under `detail` and a fixed `code`. */
export const coded = (status: number, code: string, detail = 'x'): Response => json(status, { detail, code })
/** Main's usual refusal: a sentence under `detail`. */
export const refusal = (status: number, detail: string): Response => json(status, { detail })
export const SIGNED_OUT = () => refusal(401, 'log in required')

/** An empty project's Home payload: the default for tests that merely land on Home. */
export const EMPTY_HOME = {
  day: null, events_available: false,
  totals: { events: null, events_time_unknown: null, species_labels: null,
    cameras_with_photos: 0, cameras_registered: 0 },
  species: [],
  week: { iso_week: '2026-W51', label: '', total_events: null, days: [] },
  cameras: [], latest_photos: [],
}

export type Handler = (init: RequestInit | undefined) => Response | Promise<Response>
export interface Backend {
  fetch: ReturnType<typeof vi.fn>
  routes: Record<string, Handler>
  paths(): string[]
}

const DEFAULTS: Record<string, unknown> = { 'GET /api/home': EMPTY_HOME, 'GET /api/notices': [] }

/** A fetch mock keyed by "METHOD /path"; unknown routes fail the test loudly. */
export function mockBackend(routes: Record<string, Handler>): Backend {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const key = `${init?.method ?? 'GET'} ${String(input)}`
    const h = routes[key] ?? (key in DEFAULTS ? () => json(200, DEFAULTS[key]) : undefined)
    if (!h) throw new Error(`unmocked request ${key}`)
    return h(init)
  })
  vi.stubGlobal('fetch', fetchMock)
  return {
    fetch: fetchMock,
    routes,
    paths: () => fetchMock.mock.calls.map((c) => String(c[0])),
  }
}

/** Resolves once the fetch mock has made no new call for a few ticks (network idle). */
export async function settled(b: Backend, quietMs = 60): Promise<void> {
  let seen = -1
  for (let quiet = 0; quiet < 3;) {
    const n = b.fetch.mock.calls.length
    quiet = n === seen ? quiet + 1 : 0
    seen = n
    await new Promise((r) => setTimeout(r, quietMs / 3))
  }
}

const probe: { navigate: ReturnType<typeof useNavigate> | null; visited: string[] } = {
  navigate: null, visited: [],
}
/** Every distinct pathname the router has shown, in order, for the current render. */
export const visitedPaths = () => [...probe.visited]
export const currentPath = () => probe.visited[probe.visited.length - 1]
function Probe() {
  const navigate = useNavigate()
  const { pathname } = useLocation()
  useEffect(() => {
    if (probe.visited[probe.visited.length - 1] !== pathname) probe.visited.push(pathname)
  }, [pathname])
  useEffect(() => { probe.navigate = navigate }, [navigate])
  return null
}
export function nav(to: string | number) {
  if (!probe.navigate) throw new Error('no router')
  if (typeof to === 'number') probe.navigate(to)
  else probe.navigate(to)
}

function LogoutProbe() {
  const { logout } = useAuth()
  return <button type="button" onClick={() => void logout()}>{t('toolbar.sign_out')}</button>
}

/**
 * Renders the app as a tab that signed in earlier (it holds a token; whether the session still
 * exists is up to the mocked /api/status). Pass `token: null` for a tab that never did.
 */
export function renderApp(entries: Array<string | { pathname: string; state?: unknown }>,
  index?: number, { token = TOKEN }: { token?: string | null } = {}) {
  probe.visited = []
  if (token !== null) setToken(token)
  const queryClient: QueryClient = createQueryClient()
  const utils = render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={entries} initialIndex={index}>
        <Probe />
        <SessionProvider>
          <AppRoutes />
          <LogoutProbe />
        </SessionProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return { queryClient, ...utils }
}
