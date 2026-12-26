import type { paths } from './schema'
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

/** Register (or clear with null) the callback fired when any request returns 401. */
export function setOnUnauthorized(cb: (() => void) | null): void {
  onUnauthorized = cb
}

async function toApiError(res: Response): Promise<ApiError> {
  try {
    const body: unknown = await res.json()
    const err = (body as { error?: { code?: unknown; message?: unknown } } | null)?.error
    if (err && typeof err.code === 'string' && typeof err.message === 'string') {
      return new ApiError(res.status, err.code, err.message)
    }
  } catch {
    // body was not JSON; fall through to the generic error
  }
  return new ApiError(res.status, 'http_error', `Request failed (${res.status})`)
}

/** The only routes that work without a session token. */
const NO_TOKEN = new Set(['/api/health', '/api/auth/login'])

export interface RequestOptions {
  /** Values for `{name}` placeholders in the path (typed per route in `api`). */
  params?: Record<string, string | number>
  /** Do not invoke the onUnauthorized callback on 401 (e.g. for the login request). */
  suppressUnauthorized?: boolean
}

type Json<R> = R extends { content: { 'application/json': infer C } } ? C : undefined
type Method = 'get' | 'post'
/** Paths of the generated schema that have this method. */
type PathWith<M extends Method> = {
  [P in keyof paths]: paths[P] extends Record<M, { responses: unknown }> ? P : never
}[keyof paths]
type Operation<P extends PathWith<M>, M extends Method> = paths[P][M]
/** The 2xx response body; undefined for a response without one. */
type Result<O> = O extends { responses: infer R }
  ? { [S in keyof R]: S extends 200 | 201 | 202 | 204 ? Json<R[S]> : never }[keyof R] : never
type Body<O> = O extends { requestBody: infer B } ? Json<B> : undefined
type Query<O> = O extends { parameters: { query?: infer Q } } ? NonNullable<Q> : never
type QueryOption<Q> = [Q] extends [never] ? { query?: never }
  : Record<never, never> extends Q ? { query?: Q } : { query: Q }

/** Path parameters ({batch_id}); required exactly when the route has them. */
type PathParams<O> = O extends { parameters: { path: infer P } }
  ? (P extends Record<string, string | number> ? P : never) : never
type ParamOption<O> = [PathParams<O>] extends [never] ? { params?: never } : { params: PathParams<O> }

type GetOptions<P extends PathWith<'get'>> = RequestOptions & ParamOption<Operation<P, 'get'>>
  & QueryOption<Query<Operation<P, 'get'>>>
/** The options may be left out unless a query parameter is required. */
type GetArgs<P extends PathWith<'get'>> = Record<never, never> extends GetOptions<P>
  ? [opts?: GetOptions<P>] : [opts: GetOptions<P>]
/** The body may be left out only when the route takes none. */
type PostOptions<P extends PathWith<'post'>> = RequestOptions & ParamOption<Operation<P, 'post'>>
type PostOptArg<P extends PathWith<'post'>> = Record<never, never> extends PostOptions<P>
  ? [opts?: PostOptions<P>] : [opts: PostOptions<P>]
type PostArgs<P extends PathWith<'post'>> = undefined extends Body<Operation<P, 'post'>>
  ? (Record<never, never> extends PostOptions<P> ? [body?: undefined, ...opts: PostOptArg<P>]
    : [body: undefined, ...opts: PostOptArg<P>])
  : [body: Body<Operation<P, 'post'>>, ...opts: PostOptArg<P>]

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

async function request(
  method: 'GET' | 'POST', path: string, url: string, body: unknown, opts: RequestOptions = {},
): Promise<unknown> {
  const headers = new Headers({ 'X-Vanam-Request': '1', Accept: 'application/json' })
  const token = NO_TOKEN.has(path) ? null : getToken()
  if (token !== null) headers.set('X-Vanam-Token', token)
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
    if (res.status === 401) {
      // A late answer for an old token says nothing about a session started since.
      const current = getToken()
      const stale = current !== null && current !== token
      if (!stale) {
        clearToken()
        if (!opts.suppressUnauthorized) {
          try {
            onUnauthorized?.()
          } catch {
            // a faulty callback must not mask the 401
          }
        }
      }
    }
    throw await toApiError(res)
  }
  const text = await res.text()
  return text === '' ? undefined : JSON.parse(text)
}

/**
 * Typed from schema.d.ts, which is generated from the FastAPI app: the path decides the request
 * body, the query parameters and the response type. Callers cannot override them.
 */
export const api = {
  get<P extends PathWith<'get'>>(
    path: P, ...[opts]: GetArgs<P>
  ): Promise<Result<Operation<P, 'get'>>> {
    const query = (opts as { query?: Record<string, unknown> } | undefined)?.query
    const url = withQuery(fillPath(path, opts?.params), query)
    return request('GET', path, url, undefined, opts) as
      Promise<Result<Operation<P, 'get'>>>
  },
  post<P extends PathWith<'post'>>(
    path: P, ...[body, opts]: PostArgs<P>
  ): Promise<Result<Operation<P, 'post'>>> {
    return request('POST', path, fillPath(path, opts?.params), body, opts) as
      Promise<Result<Operation<P, 'post'>>>
  },
}
