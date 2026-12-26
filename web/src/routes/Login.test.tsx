import { afterEach, describe, expect, it, vi } from 'vitest'
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { t } from '../i18n'
import { LOGIN, SESSION, apiError, currentPath, json, mockBackend, renderApp, visitedPaths } from '../test/harness'

afterEach(() => vi.unstubAllGlobals())

function signedOutBackend(login: () => Response | Promise<Response>) {
  let signedIn = false
  return mockBackend({
    'GET /api/session': () => (signedIn ? json(200, SESSION) : apiError(401, 'not_authenticated')),
    'POST /api/auth/login': async () => {
      const r = await login()
      if (r.ok) signedIn = true
      return r
    },
  })
}

async function fill(user: ReturnType<typeof userEvent.setup>, name: string, pw: string) {
  await user.type(await screen.findByLabelText(t('login.username')), name)
  await user.type(screen.getByLabelText(t('login.password')), pw)
}
const submit = () => screen.getByRole('button', { name: t('login.submit') })

describe('Login', () => {
  it('has accessible, correctly typed fields', async () => {
    signedOutBackend(() => json(200, LOGIN))
    renderApp(['/login'])
    const u = await screen.findByLabelText(t('login.username'))
    const p = screen.getByLabelText(t('login.password'))
    expect(u).toHaveAttribute('autocomplete', 'username')
    expect(p).toHaveAttribute('type', 'password')
    expect(p).toHaveAttribute('autocomplete', 'current-password')
  })

  it('shows the same generic error for wrong user and wrong password, in an alert', async () => {
    signedOutBackend(() => apiError(401, 'invalid_credentials', 'Invalid user name or password.'))
    const user = userEvent.setup()
    renderApp(['/login'])
    await fill(user, 'nobody', 'x')
    await user.click(submit())
    const first = (await screen.findByText(t('login.failed'))).textContent
    await user.clear(screen.getByLabelText(t('login.username')))
    await fill(user, 'asha', 'wrong')
    await user.click(submit())
    await waitFor(() => expect(screen.getByRole('alert').textContent).toBe(first))
  })

  it('clears the password after a failed attempt', async () => {
    signedOutBackend(() => apiError(401, 'invalid_credentials'))
    const user = userEvent.setup()
    renderApp(['/login'])
    await fill(user, 'asha', 'secret')
    await user.click(submit())
    await screen.findByText(t('login.failed'))
    expect(screen.getByLabelText(t('login.password'))).toHaveValue('')
  })

  it('shows a distinct locked message', async () => {
    signedOutBackend(() => apiError(401, 'account_locked', 'This account is temporarily locked.'))
    const user = userEvent.setup()
    renderApp(['/login'])
    await fill(user, 'asha', 'x')
    await user.click(submit())
    expect(await screen.findByText(t('login.locked'))).toBeInTheDocument()
  })

  it('shows a separate message when the server cannot be reached', async () => {
    signedOutBackend(() => { throw new TypeError('fetch failed') })
    const user = userEvent.setup()
    renderApp(['/login'])
    await fill(user, 'asha', 'x')
    await user.click(submit())
    expect(await screen.findByText(t('login.network'))).toBeInTheDocument()
  })

  it('disables submit while in flight and posts once', async () => {
    let release!: (r: Response) => void
    const b = signedOutBackend(() => new Promise<Response>((res) => { release = res }))
    const user = userEvent.setup()
    renderApp(['/login'])
    await fill(user, 'asha', 'x')
    const btn = submit()
    await user.click(btn)
    expect(btn).toBeDisabled()
    await user.click(btn)
    release(json(200, LOGIN))
    await screen.findByRole('heading', { name: t('home.welcome_title') })
    expect(b.paths().filter((p) => p === '/api/auth/login')).toHaveLength(1)
  })

  it('navigates to / on success, credentials only in the POST body', async () => {
    const b = signedOutBackend(() => json(200, LOGIN))
    const user = userEvent.setup()
    renderApp(['/login'])
    await fill(user, 'asha', 'pw1')
    await user.click(submit())
    await screen.findByRole('heading', { name: t('home.welcome_title') })
    const call = b.fetch.mock.calls.find((c) => c[0] === '/api/auth/login')!
    expect(JSON.parse((call[1] as RequestInit).body as string)).toEqual({ name: 'asha', password: 'pw1' })
  })

  it('returns to the originally requested known path', async () => {
    signedOutBackend(() => json(200, LOGIN))
    const user = userEvent.setup()
    renderApp([{ pathname: '/login', state: { from: '/visits' } }])
    await fill(user, 'asha', 'x')
    await user.click(submit())
    expect(await screen.findByRole('heading', { name: t('nav.visits') })).toBeInTheDocument()
  })

  it.each(['//evil.example', 'https://evil.example', '/unknown', 'javascript:alert(1)'])(
    'ignores unsafe redirect target %s', async (from) => {
      signedOutBackend(() => json(200, LOGIN))
      const user = userEvent.setup()
      renderApp([{ pathname: '/login', state: { from } }])
      await fill(user, 'asha', 'x')
      await user.click(submit())
      await screen.findByRole('heading', { name: t('home.welcome_title') })
      // The probe records paths in an effect, which may run just after the heading appears.
      await waitFor(() => expect(currentPath()).toBe('/'))
      expect(visitedPaths().filter((v) => v !== '/login' && v !== '/')).toEqual([])
    })

  it('moves focus to the cleared password field after a failure', async () => {
    signedOutBackend(() => apiError(401, 'invalid_credentials'))
    const user = userEvent.setup()
    renderApp(['/login'])
    await fill(user, 'asha', 'secret')
    await user.click(submit())
    await screen.findByText(t('login.failed'))
    await waitFor(() => expect(submit()).toBeEnabled())
    const pw = screen.getByLabelText(t('login.password'))
    expect(document.activeElement).toBe(pw)
    expect(pw).toHaveValue('')
    expect(screen.getByRole('alert')).toHaveTextContent(t('login.failed'))
  })

  it('stays consistent when the session fetch fails after a good login; next submit works', async () => {
    let sessionCalls = 0
    mockBackend({
      'GET /api/session': () => {
        sessionCalls += 1
        if (sessionCalls === 1) return apiError(401, 'not_authenticated') // startup probe
        if (sessionCalls === 2) return apiError(500, 'server_error') // fetch after login
        return json(200, SESSION)
      },
      'POST /api/auth/login': () => json(200, LOGIN),
    })
    const user = userEvent.setup()
    renderApp(['/login'])
    await fill(user, 'asha', 'x')
    await user.click(submit())
    expect(await screen.findByText(t('login.unexpected'))).toBeInTheDocument()
    await waitFor(() => expect(submit()).toBeEnabled())
    await user.type(screen.getByLabelText(t('login.password')), 'x')
    await user.click(submit())
    await screen.findByRole('heading', { name: t('home.welcome_title') })
  })
})
