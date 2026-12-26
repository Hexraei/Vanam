import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, api, setOnUnauthorized } from './client'
import { clearToken, getToken, setToken } from './token'

function mockFetch(status: number, body: unknown) {
  const fn = vi.fn(async () => new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  }))
  vi.stubGlobal('fetch', fn)
  return fn
}

afterEach(() => {
  vi.unstubAllGlobals()
  setOnUnauthorized(null)
})

const sentToken = (fn: ReturnType<typeof mockFetch>, call = 0) => {
  const [, init] = fn.mock.calls[call] as unknown as [string, RequestInit]
  return new Headers(init.headers).get('X-Vanam-Token')
}

describe('session token', () => {
  it('is sent on writes and never on reads', async () => {
    setToken('tok')
    const fn = mockFetch(200, {})
    await api.get('/api/home')
    await api.post('/api/logout')
    await api.get('/api/status')
    expect([0, 1, 2].map((i) => sentToken(fn, i))).toEqual([null, 'tok', null])
  })

  it('is omitted when there is none', async () => {
    const fn = mockFetch(200, {})
    await api.post('/api/login', { name: 'a', password: 'b' })
    expect(sentToken(fn)).toBeNull()
  })

  it('is dropped on a 401, even a suppressed one, but not on other errors', async () => {
    setToken('tok')
    mockFetch(500, {})
    await api.get('/api/home').catch(() => 0)
    expect(getToken()).toBe('tok')
    mockFetch(401, {})
    await api.get('/api/home', { suppressUnauthorized: true }).catch(() => 0)
    expect(getToken()).toBeNull()
  })

  it('a late 401 for an old token leaves a newer session alone', async () => {
    setToken('old')
    let answer!: (r: Response) => void
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>((r) => { answer = r })))
    const cb = vi.fn()
    setOnUnauthorized(cb)
    const pending = api.get('/api/home').catch((e: unknown) => e)
    setToken('new')
    answer(new Response('{}', { status: 401 }))
    expect(await pending).toMatchObject({ status: 401 })
    expect(getToken()).toBe('new')
    expect(cb).not.toHaveBeenCalled()
  })

  it('still works when the browser blocks storage', () => {
    for (const m of ['getItem', 'setItem', 'removeItem'] as const) {
      vi.spyOn(Storage.prototype, m).mockImplementation(() => { throw new Error('blocked') })
    }
    setToken('tok')
    expect(getToken()).toBe('tok')
    clearToken()
    expect(getToken()).toBeNull()
    vi.restoreAllMocks()
  })
})

describe('api client', () => {
  it('adds the guard header and sends same-origin credentials on GET', async () => {
    const fn = mockFetch(200, { status: 'ok' })
    const out = await api.get('/api/status')
    expect(out).toEqual({ status: 'ok' })
    const [path, init] = fn.mock.calls[0] as unknown as [string, RequestInit]
    expect(path).toBe('/api/status')
    expect(new Headers(init.headers).get('X-Vanam-Request')).toBe('1')
    expect(init.credentials).toBe('same-origin')
  })

  it('posts JSON with the guard header', async () => {
    const fn = mockFetch(200, { ok: true })
    await api.post('/api/login', { name: 'a', password: 'b' })
    const [, init] = fn.mock.calls[0] as unknown as [string, RequestInit]
    expect(init.method).toBe('POST')
    const headers = new Headers(init.headers)
    expect(headers.get('X-Vanam-Request')).toBe('1')
    expect(headers.get('Content-Type')).toBe('application/json')
    expect(init.body).toBe(JSON.stringify({ name: 'a', password: 'b' }))
  })

  it('puts query parameters in the URL, encoded, and skips empty ones', async () => {
    const fn = mockFetch(200, {})
    await api.get('/api/home', { query: { week: '2026-W51&x=1' } })
    await api.get('/api/home', { query: { week: null } })
    expect(fn.mock.calls.map((c) => (c as unknown[])[0])).toEqual(
      ['/api/home?week=2026-W51%26x%3D1', '/api/home'])
  })

  it('maps an error body to ApiError', async () => {
    mockFetch(403, { error: { code: 'forbidden', message: 'No.' } })
    const err = await api.get('/api/home').catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toMatchObject({ status: 403, code: 'forbidden', message: 'No.' })
  })

  it('reads both plain-text shapes and turns known sentences into codes', async () => {
    const failing = async (status: number, body: unknown) => {
      mockFetch(status, body)
      return api.get('/api/imports').catch((e: unknown) => e)
    }
    expect(await failing(403, { error: 'account is locked until 2027-01-01T00:00:00+00:00' }))
      .toMatchObject({ status: 403, code: 'account_locked' })
    expect(await failing(403, { detail: 'your role cannot import' })).toMatchObject({ code: 'forbidden' })
    expect(await failing(400, { detail: 'something new' })).toMatchObject({ status: 400, code: 'http_error' })
    expect(await failing(422, { detail: [{ loc: ['body'], msg: 'x' }] })).toMatchObject({ status: 422, code: 'http_error' })
  })

  it('treats a refused token as the end of the session, but not a refused role', async () => {
    setToken('tok')
    const cb = vi.fn()
    setOnUnauthorized(cb)
    mockFetch(403, { detail: 'your role cannot import' })
    await api.post('/api/import/stop').catch(() => 0)
    expect(cb).not.toHaveBeenCalled()
    expect(getToken()).toBe('tok')
    mockFetch(403, { detail: 'forbidden' })
    await expect(api.post('/api/import/stop')).rejects.toMatchObject({ code: 'token_rejected' })
    expect(cb).toHaveBeenCalledTimes(1)
    expect(getToken()).toBeNull()
  })

  it('falls back to a generic ApiError when the body is not the error shape', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('oops', { status: 502 })))
    const err = await api.get('/api/home').catch((e: unknown) => e)
    expect(err).toMatchObject({ status: 502, code: 'http_error' })
  })

  it('calls onUnauthorized on 401 and still throws', async () => {
    mockFetch(401, { error: { code: 'unauthorized', message: 'Sign in.' } })
    const cb = vi.fn()
    setOnUnauthorized(cb)
    await expect(api.get('/api/status')).rejects.toMatchObject({ status: 401 })
    expect(cb).toHaveBeenCalledTimes(1)
  })

  it('returns undefined for an empty 200/202 body', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('', { status: 202 })))
    await expect(api.post('/api/logout')).resolves.toBeUndefined()
    vi.stubGlobal('fetch', vi.fn(async () => new Response('', { status: 200 })))
    await expect(api.get('/api/home')).resolves.toBeUndefined()
  })

  it('wraps a network failure as ApiError status 0 network_error', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('Failed to fetch') }))
    const err = await api.get('/api/home').catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toMatchObject({ status: 0, code: 'network_error' })
  })

  it('does not let a throwing onUnauthorized mask the 401 ApiError', async () => {
    mockFetch(401, { error: { code: 'unauthorized', message: 'Sign in.' } })
    setOnUnauthorized(() => { throw new Error('boom') })
    await expect(api.get('/api/status')).rejects.toMatchObject({ status: 401, code: 'unauthorized' })
  })

  it('suppressUnauthorized skips the callback but still throws', async () => {
    mockFetch(401, { error: { code: 'bad_credentials', message: 'No.' } })
    const cb = vi.fn()
    setOnUnauthorized(cb)
    await expect(api.post('/api/login', { name: '', password: '' }, { suppressUnauthorized: true }))
      .rejects.toMatchObject({ status: 401, code: 'bad_credentials' })
    expect(cb).not.toHaveBeenCalled()
    await expect(api.get('/api/status', { suppressUnauthorized: true }))
      .rejects.toMatchObject({ status: 401 })
    expect(cb).not.toHaveBeenCalled()
  })
})

describe('refusals with a fixed code', () => {
  afterEach(() => vi.unstubAllGlobals())
  it('use the code, not the sentence', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(
      JSON.stringify({ detail: 'the photos are already copied; this step runs to its end', code: 'not_stoppable' }),
      { status: 409, headers: { 'Content-Type': 'application/json' } })))
    await expect(api.post('/api/import/stop')).rejects.toMatchObject({ status: 409, code: 'not_stoppable' })
  })
})

describe('file downloads', () => {
  it('send the token, and lose the session like any other call', async () => {
    setToken('tok')
    const fn = vi.fn(async () => new Response('x', { headers: { 'Content-Disposition': 'attachment; filename="r.csv"' } }))
    vi.stubGlobal('fetch', fn)
    const params = { report_id: 'r/1', name: 'a.csv' }
    const got = await api.download('/api/reports/{report_id}/files/{name}', { params })
    expect(got.name).toBe('r.csv')
    expect(await got.blob.text()).toBe('x')
    expect(sentToken(fn as never)).toBe('tok')
    expect((fn.mock.calls as unknown as string[][])[0][0]).toBe('/api/reports/r%2F1/files/a.csv')
    mockFetch(401, {})
    await api.download('/api/reports/{report_id}/files/{name}', { params }).catch(() => 0)
    expect(getToken()).toBeNull()
  })
})
