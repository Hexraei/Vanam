import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, api, setCsrf, setUnauthorizedHandler } from './client'

function respond(status: number, body: unknown) {
  return vi.fn().mockResolvedValue(new Response(JSON.stringify(body), {
    status, headers: { 'Content-Type': 'application/json' } }))
}

afterEach(() => { vi.unstubAllGlobals(); setCsrf(null) })

describe('api client', () => {
  it('sends csrf header on send()', async () => {
    const fetchMock = respond(200, { ok: true })
    vi.stubGlobal('fetch', fetchMock)
    setCsrf('a'.repeat(32))
    await api.send('POST', '/api/logout')
    const init = fetchMock.mock.calls[0][1] as RequestInit
    expect(new Headers(init.headers).get('X-CSRF-Token')).toBe('a'.repeat(32))
    expect(init.credentials).toBe('same-origin')
  })

  it('401 redirects to /login?next=current path', async () => {
    vi.stubGlobal('fetch', respond(401, { detail: 'log in required' }))
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    window.history.pushState({}, '', '/review/7')
    await expect(api.get('/api/events/7')).rejects.toBeInstanceOf(ApiError)
    expect(handler).toHaveBeenCalledWith('/review/7')
  })

  it('401 keeps the query string so second review stays blind after login', async () => {
    vi.stubGlobal('fetch', respond(401, { detail: 'log in required' }))
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    window.history.pushState({}, '', '/review/7?mode=second_review')
    await expect(api.get('/api/events/7?mode=second_review')).rejects.toBeInstanceOf(ApiError)
    expect(handler).toHaveBeenCalledWith('/review/7?mode=second_review')
  })

  it('quiet 401 does not redirect', async () => {
    vi.stubGlobal('fetch', respond(401, {}))
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    await expect(api.get('/api/session', { quiet401: true })).rejects.toMatchObject({ status: 401 })
    expect(handler).not.toHaveBeenCalled()
  })

  it('error body is exposed on ApiError', async () => {
    vi.stubGlobal('fetch', respond(403, { error: 'invalid user name or password' }))
    await expect(api.send('POST', '/api/login', {})).rejects.toMatchObject({
      status: 403, message: 'invalid user name or password' })
  })
})
