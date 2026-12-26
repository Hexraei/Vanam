import serverText from './server-text.json'
import type { FileRoutes, GetRoutes, PostRoutes } from './types'
import { clearToken, getToken } from './token'

export class ApiError extends Error {
  readonly status: number
  readonly code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

let onUnauthorized: (() => void) | null = null

/** Register (or clear with null) the callback fired when any request finds the session over. */
export function setOnUnauthorized(cb: (() => void) | null): void {
  onUnauthorized = cb
}

const TEXT_CODES = Object.entries(serverText)

/** Main answers with sentences, not codes; the ones the app acts on are listed in server-text.json. */
function codeForText(text: string): string {
  return TEXT_CODES.find(([start]) => text.startsWith(start))?.[1] ?? 'http_error'
}

/**
 * Four error bodies exist: {error: {code, message}}, {error: "text"}, {detail: "text" | [...]} and
 * {detail: "text", code: "fixed_code"}, the refusals of the import actions. A code wins over text.
 */
async function toApiError(res: Response): Promise<ApiError> {
  const body = await res.json().catch(() => null) as { error?: unknown; detail?: unknown; code?: unknown } | null
  const err = body?.error as { code?: unknown; message?: unknown } | string | null | undefined
  if (err && typeof err === 'object' && typeof err.code === 'string' && typeof err.message === 'string') {
    return new ApiError(res.status, err.code, err.message)
  }
  const text = typeof err === 'string' ? err : body?.detail
  if (typeof text === 'string' && typeof body?.code === 'string') return new ApiError(res.status, body.code, text)
  if (typeof text === 'string') return new ApiError(res.status, codeForText(text), text)
  return new ApiError(res.status, 'http_error', `Request failed (${res.status})`)
}

/**
 * True when this tab's session is over: the cookie is no longer known, or a sign-in in another
 * tab replaced the session, so this tab's token no longer matches.
 */
export const isSessionLost = (e: unknown): boolean =>
  e instanceof ApiError && (e.status === 401 || e.code === 'token_rejected')

export interface RequestOptions {
  /** Values for `{name}` placeholders in the path (typed per route in `api`). */
  params?: Record<string, string | number>
  /** Do not invoke the onUnauthorized callback when the session is over (e.g. for the login request). */
  suppressUnauthorized?: boolean
}

type Part<R, K extends string> = R extends Record<K, infer V> ? V : never
type ParamOption<R> = [Part<R, 'params'>] extends [never] ? { params?: never } : { params: Part<R, 'params'> }
type QueryOption<R> = [Part<R, 'query'>] extends [never] ? { query?: never } : { query?: Part<R, 'query'> }

type GetOptions<P extends keyof GetRoutes> = Omit<RequestOptions, 'params'> & ParamOption<GetRoutes[P]>
  & QueryOption<GetRoutes[P]>
type PostOptions<P extends keyof PostRoutes> = Omit<RequestOptions, 'params'> & ParamOption<PostRoutes[P]>
  & QueryOption<PostRoutes[P]>
/** The options may be left out unless the path has parameters. */
type OptArg<O> = Record<never, never> extends O ? [opts?: O] : [opts: O]
/** The body may be left out only when the route takes none. */
type PostArgs<P extends keyof PostRoutes> = [Part<PostRoutes[P], 'body'>] extends [never]
  ? (Record<never, never> extends PostOptions<P> ? [body?: undefined, ...opts: OptArg<PostOptions<P>>]
    : [body: undefined, ...opts: OptArg<PostOptions<P>>])
  : [body: Part<PostRoutes[P], 'body'>, ...opts: OptArg<PostOptions<P>>]

function fillPath(path: string, params: Record<string, string | number> | undefined): string {
  if (!params) return path
  return path.replace(/\{(\w+)\}/g, (m, k: string) =>
    k in params ? encodeURIComponent(String(params[k])) : m)
}

function withQuery(path: string, query: Record<string, unknown> | undefined): string {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(query ?? {})) {
    if (v !== undefined && v !== null) q.set(k, String(v))
  }
  const text = q.toString()
  return text === '' ? path : `${path}?${text}`
}

async function send(
  method: 'GET' | 'POST', url: string, body: unknown, opts: RequestOptions = {}, withToken = method !== 'GET',
): Promise<Response> {
  const headers = new Headers({ 'X-Vanam-Request': '1', Accept: 'application/json' })
  const token = getToken()
  // Reads need only the cookie, so the second secret travels on writes and file downloads alone.
  if (withToken && token !== null) headers.set('X-Vanam-Token', token)
  const init: RequestInit = { method, headers, credentials: 'same-origin' }
  if (body !== undefined) {
    headers.set('Content-Type', 'application/json')
    init.body = JSON.stringify(body)
  }
  let res: Response
  try {
    res = await fetch(url, init)
  } catch {
    throw new ApiError(0, 'network_error', 'Could not reach the Vanam server.')
  }
  if (!res.ok) {
    const error = await toApiError(res)
    if (isSessionLost(error)) {
      // A late answer for an old token says nothing about a session started since.
      const current = getToken()
      const stale = current !== null && current !== token
      if (!stale) {
        clearToken()
        if (!opts.suppressUnauthorized) {
          try {
            onUnauthorized?.()
          } catch {
            // a faulty callback must not mask the error
          }
        }
      }
    }
    throw error
  }
  return res
}

async function request(
  method: 'GET' | 'POST', url: string, body: unknown, opts?: RequestOptions,
): Promise<unknown> {
  const text = await (await send(method, url, body, opts)).text()
  return text === '' ? undefined : JSON.parse(text)
}

/** Typed from the route table in types.ts: the path decides the body, the query and the response. */
export const api = {
  get<P extends keyof GetRoutes>(path: P, ...[opts]: OptArg<GetOptions<P>>): Promise<GetRoutes[P]['res']> {
    const o = opts as (RequestOptions & { query?: Record<string, unknown> }) | undefined
    return request('GET', withQuery(fillPath(path, o?.params), o?.query), undefined, o) as
      Promise<GetRoutes[P]['res']>
  },
  post<P extends keyof PostRoutes>(path: P, ...[body, opts]: PostArgs<P>): Promise<PostRoutes[P]['res']> {
    const o = opts as (RequestOptions & { query?: Record<string, unknown> }) | undefined
    return request('POST', withQuery(fillPath(path, o?.params), o?.query), body, o) as Promise<PostRoutes[P]['res']>
  },
  /** A file, and the name the server gave it. The server asks for the token here too. */
  async download<P extends keyof FileRoutes>(path: P, opts: { params: FileRoutes[P]['params'] }):
  Promise<{ blob: Blob; name: string | null }> {
    const res = await send('GET', fillPath(path, opts.params), undefined, undefined, true)
    const name = /filename="([^"]+)"/.exec(res.headers.get('Content-Disposition') ?? '')?.[1] ?? null
    return { blob: await res.blob(), name }
  },
}
