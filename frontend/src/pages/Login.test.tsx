import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Route } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { renderWith } from '../test/render'
import { Login } from './Login'

/** Answers /api/login with (status, body) and the public /api/mock flag with `mock`;
 * a fresh Response per call, since a body can only be read once. */
function stubFetch(status: number, body: unknown, mock = false) {
  const json = (b: unknown, st = 200) => new Response(JSON.stringify(b), {
    status: st, headers: { 'Content-Type': 'application/json' } })
  vi.stubGlobal('fetch', vi.fn(async (url: string) =>
    String(url).startsWith('/api/mock') ? json({ mock }) : json(body, status)))
}

afterEach(() => vi.unstubAllGlobals())

async function submit(name: string, password: string) {
  await userEvent.type(screen.getByLabelText('Name'), name)
  await userEvent.type(screen.getByLabelText('Password'), password)
  await userEvent.click(screen.getByRole('button', { name: 'Log in' }))
}

describe('Login', () => {
  it('wrong password shows server error inline', async () => {
    stubFetch(403, { error: 'invalid user name or password' })
    renderWith(<Login />, { session: null, path: '/login' })
    await submit('rani', 'nope')
    expect(await screen.findByRole('alert')).toHaveTextContent('invalid user name or password')
  })

  it('success navigates to next param', async () => {
    stubFetch(200, { user: { id: 1, name: 'rani', role: 'ranger' }, csrf: 'c'.repeat(32) })
    renderWith(<Login />, { session: null, path: '/login?next=/review/7',
                            routes: <Route path="/review/7" element={<p>event seven</p>} /> })
    await submit('rani', 'rani-password-1')
    expect(await screen.findByText('event seven')).toBeInTheDocument()
  })

  it('a new login drops data cached for the previous user', async () => {
    stubFetch(200, { user: { id: 2, name: 'rani', role: 'ranger' }, csrf: 'c'.repeat(32) })
    const { client } = renderWith(<Login />, { session: null, path: '/login?next=/review/7',
                                    routes: <Route path="/review/7" element={<p>event seven</p>} /> })
    client.setQueryData(['event', 7, 'review'], { id: 7, restricted: 'protection officer view' })
    client.setQueryData(['queue', 'pending', null], [{ event_id: 7 }])
    await submit('rani', 'rani-password-1')
    expect(await screen.findByText('event seven')).toBeInTheDocument()
    expect(client.getQueryData(['event', 7, 'review'])).toBeUndefined()
    expect(client.getQueryData(['queue', 'pending', null])).toBeUndefined()
    expect(client.getQueryData(['session'])).toMatchObject({ user: { id: 2 } })
  })

  it('shows the mock strip when model output is mock', async () => {
    stubFetch(403, {}, true)
    renderWith(<Login />, { session: null, path: '/login' })
    expect(await screen.findByTestId('mock-strip')).toBeInTheDocument()
  })

  it('has no text besides the form', () => {
    renderWith(<Login />, { session: null, path: '/login' })
    expect(screen.queryAllByRole('paragraph')).toHaveLength(0)
  })
})
