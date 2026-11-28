import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Route } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { renderWith } from '../test/render'
import { Login } from './Login'

function stubFetch(status: number, body: unknown) {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(body), {
    status, headers: { 'Content-Type': 'application/json' } })))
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

  it('has no text besides the form', () => {
    renderWith(<Login />, { session: null, path: '/login' })
    expect(screen.queryAllByRole('paragraph')).toHaveLength(0)
  })
})
