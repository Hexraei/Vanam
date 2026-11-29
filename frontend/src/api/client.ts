/** Fetch wrapper for /api: same-origin cookies, CSRF header, JSON errors, 401 → login. */

export class ApiError extends Error {
  status: number
  body: unknown
  constructor(status: number, message: string, body: unknown) {
    super(message)
    this.status = status
    this.body = body
  }
}

let csrf: string | null = null
export function setCsrf(token: string | null): void { csrf = token }

let onUnauthorized: (path: string) => void = (path) => {
  window.location.assign(`/login?next=${encodeURIComponent(path)}`)
}
export function setUnauthorizedHandler(fn: (path: string) => void): void { onUnauthorized = fn }

interface Options { quiet401?: boolean }

async function handle<T>(resp: Response, opts: Options): Promise<T> {
  if (resp.status === 204) return undefined as T
  const data: unknown = await resp.json().catch(() => null)
  if (!resp.ok) {
    if (resp.status === 401 && !opts.quiet401) onUnauthorized(window.location.pathname + window.location.search)
    const d = (data ?? {}) as { error?: string, detail?: unknown }
    const message = d.error ?? (typeof d.detail === 'string' ? d.detail : resp.statusText)
    throw new ApiError(resp.status, message, data)
  }
  return data as T
}

async function request<T>(method: string, path: string, body?: unknown,
                          opts: Options = {}): Promise<T> {
  const headers = new Headers({ Accept: 'application/json' })
  if (body !== undefined) headers.set('Content-Type', 'application/json')
  if (method !== 'GET' && csrf) headers.set('X-CSRF-Token', csrf)
  const resp = await fetch(path, {
    method, headers, credentials: 'same-origin',
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  return handle<T>(resp, opts)
}

export const api = {
  get: <T>(path: string, opts?: Options) => request<T>('GET', path, undefined, opts),
  send: <T>(method: 'POST' | 'PUT' | 'DELETE', path: string, body?: unknown, opts?: Options) =>
    request<T>(method, path, body, opts),
  /** Multipart form POST (file upload): the browser sets the Content-Type boundary. */
  upload: async <T>(path: string, form: FormData, opts: Options = {}): Promise<T> => {
    const headers = new Headers({ Accept: 'application/json' })
    if (csrf) headers.set('X-CSRF-Token', csrf)
    const resp = await fetch(path, { method: 'POST', headers, credentials: 'same-origin', body: form })
    return handle<T>(resp, opts)
  },
}
