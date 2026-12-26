import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { api } from '../api/client'
import { t } from '../i18n'
import { getToken } from '../api/token'
import {
  LOGIN, SESSION, TOKEN, apiError, json, mockBackend, nav, renderApp, settled, visitedPaths,
} from '../test/harness'

afterEach(() => vi.unstubAllGlobals())

describe('session', () => {
  it('a 401 on app start is just logged out: no session-ended message', async () => {
    mockBackend({ 'GET /api/session': () => apiError(401, 'not_authenticated') })
    renderApp(['/'])
    await screen.findByRole('heading', { name: t('login.title') })
    expect(screen.queryByText(t('session.ended'))).not.toBeInTheDocument()
  })

  it('loads the session and renders Home when signed in', async () => {
    mockBackend({ 'GET /api/session': () => json(200, SESSION) })
    renderApp(['/'])
    expect(await screen.findByRole('heading', { name: t('home.welcome_title') })).toBeInTheDocument()
  })

  it('a 401 mid-session goes to /login with the message and clears the cache', async () => {
    mockBackend({
      'GET /api/session': () => json(200, SESSION),
      'GET /api/auth/me': () => apiError(401, 'not_authenticated'),
    })
    const { queryClient } = renderApp(['/'])
    await screen.findByRole('heading', { name: t('home.welcome_title') })
    await act(async () => { await api.get('/api/auth/me').catch(() => undefined) })
    expect(await screen.findByText(t('session.ended'))).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: t('login.title') })).toBeInTheDocument()
    await waitFor(() => expect(queryClient.getQueryCache().getAll()).toHaveLength(0))
  })

  it('logout clears the cache, replaces history and Back does not show data', async () => {
    const b = mockBackend({
      'GET /api/session': () => json(200, SESSION),
      'POST /api/auth/logout': () => new Response(null, { status: 204 }),
    })
    const user = userEvent.setup()
    const { queryClient } = renderApp(['/', '/visits'], 1)
    await screen.findByRole('heading', { name: t('nav.visits') })
    await user.click(screen.getByRole('button', { name: t('toolbar.sign_out') }))
    await screen.findByRole('heading', { name: t('login.title') })
    expect(b.paths()).toContain('/api/auth/logout')
    expect(screen.queryByText(t('session.ended'))).not.toBeInTheDocument()
    act(() => nav(-1))
    await screen.findByRole('heading', { name: t('login.title') })
    expect(screen.queryByRole('heading', { name: t('home.welcome_title') })).not.toBeInTheDocument()
    await waitFor(() => expect(queryClient.getQueryCache().getAll()).toHaveLength(0))
  })

  it.each([
    ['network failure', () => { throw new TypeError('down') }],
    ['server error', () => apiError(500, 'server_error')],
  ])('logout still ends the session locally on %s and never throws', async (_n, post) => {
    mockBackend({
      'GET /api/session': () => json(200, SESSION),
      'POST /api/auth/logout': post as () => Response,
    })
    const user = userEvent.setup()
    const { queryClient } = renderApp(['/visits'])
    await screen.findByRole('heading', { name: t('nav.visits') })
    await user.click(screen.getByRole('button', { name: t('toolbar.sign_out') }))
    await screen.findByRole('heading', { name: t('login.title') })
    await waitFor(() => expect(queryClient.getQueryCache().getAll()).toHaveLength(0))
  })

  it('two concurrent 401s navigate once and show the message once', async () => {
    mockBackend({
      'GET /api/session': () => json(200, SESSION),
      'GET /api/auth/me': () => apiError(401, 'not_authenticated'),
      'GET /api/notices': () => apiError(401, 'not_authenticated'),
    })
    renderApp(['/visits'])
    await screen.findByRole('heading', { name: t('nav.visits') })
    await act(async () => {
      await Promise.all([api.get('/api/auth/me').catch(() => 0), api.get('/api/notices').catch(() => 0)])
    })
    expect(await screen.findAllByText(t('session.ended'))).toHaveLength(1)
    expect(visitedPaths().filter((p) => p === '/login')).toHaveLength(1)
  })

  it('the session-ended message is gone after a successful re-login', async () => {
    let signedIn = true
    mockBackend({
      'GET /api/session': () => (signedIn ? json(200, SESSION) : apiError(401, 'not_authenticated')),
      'GET /api/auth/me': () => { signedIn = false; return apiError(401, 'not_authenticated') },
      'POST /api/auth/login': () => { signedIn = true; return json(200, LOGIN) },
      'POST /api/auth/logout': () => new Response(null, { status: 204 }),
    })
    const user = userEvent.setup()
    renderApp(['/'])
    await screen.findByRole('heading', { name: t('home.welcome_title') })
    await act(async () => { await api.get('/api/auth/me').catch(() => 0) })
    await screen.findByText(t('session.ended'))
    await user.type(screen.getByLabelText(t('login.username')), 'asha')
    await user.type(screen.getByLabelText(t('login.password')), 'x')
    await user.click(screen.getByRole('button', { name: t('login.submit') }))
    await screen.findByRole('heading', { name: t('home.welcome_title') })
    await user.click(screen.getByRole('button', { name: t('toolbar.sign_out') }))
    await screen.findByRole('heading', { name: t('login.title') })
    expect(screen.queryByText(t('session.ended'))).toBeNull()
  })
})

const tokenOf = (init: RequestInit | undefined) => new Headers(init?.headers).get('X-Vanam-Token')

describe('session token', () => {
  it('a reloaded tab sends its stored token and stays signed in', async () => {
    const seen: Array<string | null> = []
    mockBackend({ 'GET /api/session': (init) => { seen.push(tokenOf(init)); return json(200, SESSION) } })
    renderApp(['/'])
    await screen.findByRole('heading', { name: t('home.welcome_title') })
    expect(seen[0]).toBe(TOKEN)
  })

  it('a new tab has no token: it shows the login page without calling the API', async () => {
    const b = mockBackend({ 'GET /api/session': () => json(200, SESSION) })
    renderApp(['/'], undefined, { token: null })
    await screen.findByRole('heading', { name: t('login.title') })
    await settled(b)
    expect(b.paths()).toEqual([])
    expect(screen.queryByText(t('session.ended'))).toBeNull()
  })

  it('login stores the returned token and later calls send it', async () => {
    const seen: Array<string | null> = []
    mockBackend({
      'GET /api/session': (init) => { seen.push(tokenOf(init)); return json(200, SESSION) },
      'POST /api/auth/login': (init) => { seen.push(tokenOf(init)); return json(200, LOGIN) },
    })
    const user = userEvent.setup()
    renderApp(['/login'], undefined, { token: null })
    await user.type(await screen.findByLabelText(t('login.username')), 'asha')
    await user.type(screen.getByLabelText(t('login.password')), 'x')
    await user.click(screen.getByRole('button', { name: t('login.submit') }))
    await screen.findByRole('heading', { name: t('home.welcome_title') })
    expect(seen.slice(0, 2)).toEqual([null, LOGIN.token])
    expect(getToken()).toBe(LOGIN.token)
    expect(JSON.stringify({ ...window.localStorage })).not.toContain(LOGIN.token)
  })

  it('logout sends the token with the POST, then drops it', async () => {
    let sent: string | null = null
    mockBackend({
      'GET /api/session': () => json(200, SESSION),
      'POST /api/auth/logout': (init) => { sent = tokenOf(init); return new Response(null, { status: 204 }) },
    })
    const user = userEvent.setup()
    renderApp(['/visits'])
    await screen.findByRole('heading', { name: t('nav.visits') })
    await user.click(screen.getByRole('button', { name: t('toolbar.sign_out') }))
    await screen.findByRole('heading', { name: t('login.title') })
    expect(sent).toBe(TOKEN)
    expect(getToken()).toBeNull()
    expect(screen.queryByText(t('login.sign_out_failed'))).toBeNull()
  })
})

describe('sign-out that does not reach the server', () => {
  it.each([
    ['network failure', () => { throw new TypeError('down') }],
    ['server error', () => apiError(500, 'server_error')],
  ])('warns on the login page after a %s, until the next sign-in', async (_n, post) => {
    mockBackend({
      'GET /api/session': () => json(200, SESSION),
      'POST /api/auth/logout': post as () => Response,
      'POST /api/auth/login': () => json(200, LOGIN),
    })
    const user = userEvent.setup()
    renderApp(['/visits'])
    await screen.findByRole('heading', { name: t('nav.visits') })
    await user.click(screen.getByRole('button', { name: t('toolbar.sign_out') }))
    expect(await screen.findByText(t('login.sign_out_failed'))).toBeVisible()
    expect(getToken()).toBeNull()
    await user.type(screen.getByLabelText(t('login.username')), 'asha')
    await user.type(screen.getByLabelText(t('login.password')), 'x')
    await user.click(screen.getByRole('button', { name: t('login.submit') }))
    await waitFor(() => expect(screen.queryByText(t('login.sign_out_failed'))).toBeNull())
  })

  it('does not warn when the server says the session is already over', async () => {
    mockBackend({
      'GET /api/session': () => json(200, SESSION),
      'POST /api/auth/logout': () => apiError(401, 'not_authenticated'),
    })
    const user = userEvent.setup()
    renderApp(['/visits'])
    await screen.findByRole('heading', { name: t('nav.visits') })
    await user.click(screen.getByRole('button', { name: t('toolbar.sign_out') }))
    await screen.findByRole('heading', { name: t('login.title') })
    expect(screen.queryByText(t('login.sign_out_failed'))).toBeNull()
  })
})

describe('idle lock', () => {
  const MIN = 60_000
  afterEach(() => vi.useRealTimers())

  async function signedIn(minutes: number) {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const b = mockBackend({
      'GET /api/session': () => json(200, { ...SESSION, session_idle_minutes: minutes }),
    })
    const app = renderApp(['/visits'])
    await screen.findByRole('heading', { name: t('nav.visits') })
    await act(async () => { await vi.advanceTimersByTimeAsync(10) })
    return { b, ...app }
  }
  const locked = () => screen.queryByText(t('session.ended')) !== null

  it('locks after the configured time: login page, message, no token, empty cache', async () => {
    const { b, queryClient } = await signedIn(5)
    const calls = b.paths().length
    await act(async () => { await vi.advanceTimersByTimeAsync(5 * MIN - 2000) })
    expect(locked()).toBe(false)
    await act(async () => { await vi.advanceTimersByTimeAsync(3000) })
    expect(locked()).toBe(true)
    expect(screen.getByRole('heading', { name: t('login.title') })).toBeInTheDocument()
    expect(getToken()).toBeNull()
    expect(queryClient.getQueryCache().getAll()).toHaveLength(0)
    expect(b.paths()).toHaveLength(calls) // waiting never contacts the server
  })

  it.each(['pointerDown', 'pointerMove', 'keyDown'] as const)('%s restarts the wait', async (kind) => {
    await signedIn(5)
    await act(async () => { await vi.advanceTimersByTimeAsync(4 * MIN) })
    fireEvent[kind](document.body)
    await act(async () => { await vi.advanceTimersByTimeAsync(4 * MIN) })
    expect(locked()).toBe(false)
    await act(async () => { await vi.advanceTimersByTimeAsync(MIN + 2000) })
    expect(locked()).toBe(true)
  })

  it('after a sleep past the limit the first input locks instead of resuming', async () => {
    await signedIn(5)
    vi.setSystemTime(Date.now() + 60 * MIN) // timers did not run while the computer slept
    await act(async () => { fireEvent.pointerDown(document.body) })
    expect(locked()).toBe(true)
  })

  it('does nothing on the login page', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    mockBackend({})
    renderApp(['/login'], undefined, { token: null })
    await act(async () => { await vi.advanceTimersByTimeAsync(90 * MIN) })
    expect(locked()).toBe(false)
  })
})
