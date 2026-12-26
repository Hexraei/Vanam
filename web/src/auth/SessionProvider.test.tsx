import { afterEach, describe, expect, it, vi } from 'vitest'
import { act, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { api } from '../api/client'
import { t } from '../i18n'
import { getToken } from '../api/token'
import { STATUS_POLL_MS } from './SessionProvider'
import {
  LOGIN, SESSION, SIGNED_OUT, TOKEN, USER, apiError, refusal, json, mockBackend, nav, renderApp, settled, visitedPaths,
} from '../test/harness'

afterEach(() => vi.unstubAllGlobals())

describe('session', () => {
  it('a 401 on app start is just logged out: no session-ended message', async () => {
    mockBackend({ 'GET /api/status': () => SIGNED_OUT() })
    renderApp(['/'])
    await screen.findByRole('heading', { name: t('login.title') })
    expect(screen.queryByText(t('session.ended'))).not.toBeInTheDocument()
  })

  it('loads the session and renders Home when signed in', async () => {
    mockBackend({ 'GET /api/status': () => json(200, SESSION) })
    renderApp(['/'])
    expect(await screen.findByRole('heading', { name: t('home.welcome_title') })).toBeInTheDocument()
  })

  it('a 401 mid-session goes to /login with the message and clears the cache', async () => {
    mockBackend({
      'GET /api/status': () => json(200, SESSION),
      'GET /api/imports': () => SIGNED_OUT(),
    })
    const { queryClient } = renderApp(['/'])
    await screen.findByRole('heading', { name: t('home.welcome_title') })
    await act(async () => { await api.get('/api/imports').catch(() => undefined) })
    expect(await screen.findByText(t('session.ended'))).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: t('login.title') })).toBeInTheDocument()
    await waitFor(() => expect(queryClient.getQueryCache().getAll()).toHaveLength(0))
  })

  it('logout clears the cache, replaces history and Back does not show data', async () => {
    const b = mockBackend({
      'GET /api/status': () => json(200, SESSION),
      'POST /api/logout': () => new Response(null, { status: 204 }),
    })
    const user = userEvent.setup()
    const { queryClient } = renderApp(['/', '/cameras'], 1)
    await screen.findByRole('heading', { name: t('nav.camera_traps') })
    await user.click(screen.getByRole('button', { name: t('toolbar.sign_out') }))
    await screen.findByRole('heading', { name: t('login.title') })
    expect(b.paths()).toContain('/api/logout')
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
      'GET /api/status': () => json(200, SESSION),
      'POST /api/logout': post as () => Response,
    })
    const user = userEvent.setup()
    const { queryClient } = renderApp(['/cameras'])
    await screen.findByRole('heading', { name: t('nav.camera_traps') })
    await user.click(screen.getByRole('button', { name: t('toolbar.sign_out') }))
    await screen.findByRole('heading', { name: t('login.title') })
    await waitFor(() => expect(queryClient.getQueryCache().getAll()).toHaveLength(0))
  })

  it('two concurrent 401s navigate once and show the message once', async () => {
    mockBackend({
      'GET /api/status': () => json(200, SESSION),
      'GET /api/imports': () => SIGNED_OUT(),
      'GET /api/imports/cards': () => SIGNED_OUT(),
    })
    renderApp(['/cameras'])
    await screen.findByRole('heading', { name: t('nav.camera_traps') })
    await act(async () => {
      await Promise.all([api.get('/api/imports').catch(() => 0), api.get('/api/imports/cards').catch(() => 0)])
    })
    expect(await screen.findAllByText(t('session.ended'))).toHaveLength(1)
    expect(visitedPaths().filter((p) => p === '/login')).toHaveLength(1)
  })

  it('the session-ended message is gone after a successful re-login', async () => {
    let signedIn = true
    mockBackend({
      'GET /api/status': () => (signedIn ? json(200, SESSION) : SIGNED_OUT()),
      'GET /api/imports': () => { signedIn = false; return SIGNED_OUT() },
      'POST /api/login': () => { signedIn = true; return json(200, LOGIN) },
      'POST /api/logout': () => new Response(null, { status: 204 }),
    })
    const user = userEvent.setup()
    renderApp(['/'])
    await screen.findByRole('heading', { name: t('home.welcome_title') })
    await act(async () => { await api.get('/api/imports').catch(() => 0) })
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
  it('a reloaded tab with a token stays signed in; reads never carry the token', async () => {
    const seen: Array<string | null> = []
    mockBackend({ 'GET /api/status': (init) => { seen.push(tokenOf(init)); return json(200, SESSION) } })
    renderApp(['/'])
    await screen.findByRole('heading', { name: t('home.welcome_title') })
    expect(getToken()).toBe(TOKEN)
    expect(seen.length).toBeGreaterThan(0)
    expect(seen.every((x) => x === null)).toBe(true)
  })

  it('a new tab has no token: it shows the login page without calling the API', async () => {
    const b = mockBackend({ 'GET /api/status': () => json(200, SESSION) })
    renderApp(['/'], undefined, { token: null })
    await screen.findByRole('heading', { name: t('login.title') })
    await settled(b)
    expect(b.paths()).toEqual([])
    expect(screen.queryByText(t('session.ended'))).toBeNull()
  })

  it('login stores the returned token, in this tab only', async () => {
    const seen: Array<string | null> = []
    mockBackend({
      'GET /api/status': (init) => { seen.push(tokenOf(init)); return json(200, SESSION) },
      'POST /api/login': (init) => { seen.push(tokenOf(init)); return json(200, LOGIN) },
    })
    const user = userEvent.setup()
    renderApp(['/login'], undefined, { token: null })
    await user.type(await screen.findByLabelText(t('login.username')), 'asha')
    await user.type(screen.getByLabelText(t('login.password')), 'x')
    await user.click(screen.getByRole('button', { name: t('login.submit') }))
    await screen.findByRole('heading', { name: t('home.welcome_title') })
    expect(seen.slice(0, 2)).toEqual([null, null])
    expect(getToken()).toBe(LOGIN.token)
    expect(JSON.stringify({ ...window.localStorage })).not.toContain(LOGIN.token)
  })

  it('logout sends the token with the POST, then drops it', async () => {
    let sent: string | null = null
    mockBackend({
      'GET /api/status': () => json(200, SESSION),
      'POST /api/logout': (init) => { sent = tokenOf(init); return new Response(null, { status: 204 }) },
    })
    const user = userEvent.setup()
    renderApp(['/cameras'])
    await screen.findByRole('heading', { name: t('nav.camera_traps') })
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
      'GET /api/status': () => json(200, SESSION),
      'POST /api/logout': post as () => Response,
      'POST /api/login': () => json(200, LOGIN),
    })
    const user = userEvent.setup()
    renderApp(['/cameras'])
    await screen.findByRole('heading', { name: t('nav.camera_traps') })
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
      'GET /api/status': () => json(200, SESSION),
      'POST /api/logout': () => SIGNED_OUT(),
    })
    const user = userEvent.setup()
    renderApp(['/cameras'])
    await screen.findByRole('heading', { name: t('nav.camera_traps') })
    await user.click(screen.getByRole('button', { name: t('toolbar.sign_out') }))
    await screen.findByRole('heading', { name: t('login.title') })
    expect(screen.queryByText(t('login.sign_out_failed'))).toBeNull()
  })
})

describe('a session that ends on the server', () => {
  afterEach(() => vi.useRealTimers())

  async function signedIn(status: () => Response) {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const b = mockBackend({ 'GET /api/status': status })
    const app = renderApp(['/cameras'])
    await screen.findByRole('heading', { name: t('nav.camera_traps') })
    await act(async () => { await vi.advanceTimersByTimeAsync(10) })
    return { b, ...app }
  }
  const locked = () => screen.queryByText(t('session.ended')) !== null

  it('locks the screen at the next check, without any input: login page, no token, empty cache', async () => {
    let alive = true
    const { queryClient } = await signedIn(() => (alive ? json(200, SESSION) : SIGNED_OUT()))
    await act(async () => { await vi.advanceTimersByTimeAsync(3 * STATUS_POLL_MS) })
    expect(locked()).toBe(false)
    alive = false
    await act(async () => { await vi.advanceTimersByTimeAsync(STATUS_POLL_MS + 1000) })
    expect(locked()).toBe(true)
    expect(screen.getByRole('heading', { name: t('login.title') })).toBeInTheDocument()
    expect(getToken()).toBeNull()
    expect(queryClient.getQueryCache().getAll()).toHaveLength(0)
  })

  it('only the status route is asked on a timer: the server does not count it as activity', async () => {
    const { b } = await signedIn(() => json(200, SESSION))
    const before = b.paths().length
    await act(async () => { await vi.advanceTimersByTimeAsync(10 * STATUS_POLL_MS) })
    const timed = b.paths().slice(before)
    expect(timed.length).toBeGreaterThan(5)
    expect(new Set(timed)).toEqual(new Set(['/api/status']))
  })

  it('a server that cannot be reached for a while does not sign anybody out', async () => {
    let down = false
    await signedIn(() => { if (down) throw new TypeError('down'); return json(200, SESSION) })
    down = true
    await act(async () => { await vi.advanceTimersByTimeAsync(3 * STATUS_POLL_MS) })
    expect(locked()).toBe(false)
  })

  it('nothing is asked on the login page', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const b = mockBackend({})
    renderApp(['/login'], undefined, { token: null })
    await act(async () => { await vi.advanceTimersByTimeAsync(10 * STATUS_POLL_MS) })
    expect(b.paths()).toEqual([])
  })

  it('ends here when somebody else signs in in another tab', async () => {
    let user = USER
    await signedIn(() => json(200, { ...SESSION, user }))
    user = { id: 2, name: 'Bala', role: 'admin' }
    await act(async () => { await vi.advanceTimersByTimeAsync(STATUS_POLL_MS + 1000) })
    expect(locked()).toBe(true)
    expect(screen.queryByText('Bala')).toBeNull()
  })
})

describe('a token that was replaced by a sign-in in another tab', () => {
  it('ends the session on the first refused write', async () => {
    mockBackend({
      'GET /api/status': () => json(200, SESSION), 'POST /api/import/stop': () => refusal(403, 'forbidden'),
    })
    renderApp(['/cameras'])
    await screen.findByRole('heading', { name: t('nav.camera_traps') })
    await act(async () => { await api.post('/api/import/stop').catch(() => 0) })
    expect(await screen.findByText(t('session.ended'))).toBeInTheDocument()
    expect(getToken()).toBeNull()
  })
})
