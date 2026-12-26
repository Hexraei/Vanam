// Compile-time tests of the API client, checked by `npm run typecheck` (and `npm run build`).
// Nothing here runs. Every @ts-expect-error must stay an error: if the client's types are
// loosened, the unused directive makes tsc fail.
import { api } from './client'
import type { paths as Server } from './schema'
import type { FileRoutes, GetRoutes, HistoryOut, HomeOut, LoginOut, Notice, PostRoutes, QueueCounts } from './types'

type Equal<A, B> = (<T>() => T extends A ? 1 : 2) extends (<T>() => T extends B ? 1 : 2) ? true : false
/** `exactly<Want>()(value, true)` compiles only when the value's type is exactly Want. */
const exactly = <Want>() => <Got>(got: Got, proof: Equal<Want, Got>) => [got, proof]
const isTrue = <T extends true>(proof?: T) => proof

// --- the hand-written route table against the schema generated from the server ---
type ServerWith<M extends 'get' | 'post'> = {
  [P in keyof Server]: Server[P] extends Record<M, { responses: unknown }> ? P : never
}[keyof Server]
type ServerBody<P extends keyof Server> =
  Server[P] extends { post: { requestBody: { content: { 'application/json': infer B } } } } ? B : never
type OurBody<P extends keyof PostRoutes> = PostRoutes[P] extends { body: infer B } ? B : never
type Fits<P extends keyof PostRoutes & keyof Server> =
  [OurBody<P>] extends [ServerBody<P>] ? Equal<keyof OurBody<P>, keyof ServerBody<P>> : false

export function table() {
  isTrue<[Exclude<keyof GetRoutes, ServerWith<'get'>>] extends [never] ? true : false>()
  isTrue<[Exclude<keyof PostRoutes, ServerWith<'post'>>] extends [never] ? true : false>()
  isTrue<[Exclude<keyof FileRoutes, ServerWith<'get'>>] extends [never] ? true : false>()
  // Same fields, same types, for the routes that take a body.
  isTrue<Equal<Required<OurBody<'/api/login'>>, Required<ServerBody<'/api/login'>>>>()
  isTrue<Equal<Required<OurBody<'/api/imports'>>, Required<ServerBody<'/api/imports'>>>>()
  isTrue<Equal<Required<OurBody<'/api/reports'>>, Required<ServerBody<'/api/reports'>>>>()
  // Ours are narrower here (a fixed list of kinds), so: no unknown field, and every value is allowed.
  isTrue<Fits<'/api/events/{event_id}/decision'>>()
  isTrue<Fits<'/api/events/{event_id}/second-review'>>()
  // The note is sent with a decision: both sides know the field and its type.
  isTrue<Equal<NonNullable<OurBody<'/api/events/{event_id}/decision'>['note']>, string>>()
  isTrue<Equal<NonNullable<ServerBody<'/api/events/{event_id}/decision'>['note']>, string>>()
  isTrue<Fits<'/api/triage/decide'>>()
  isTrue<Fits<'/api/triage/undo'>>()
  isTrue<Equal<OurBody<'/api/model-checks/candidates/{candidate_id}/activate'>,
    ServerBody<'/api/model-checks/candidates/{candidate_id}/activate'>>>()
  isTrue<Equal<OurBody<'/api/model-checks/rollback'>, ServerBody<'/api/model-checks/rollback'>>>()
  isTrue<Equal<Required<OurBody<'/api/import/batches/{batch_id}/backup'>>,
    Required<ServerBody<'/api/import/batches/{batch_id}/backup'>>>>()
  isTrue<Equal<Required<OurBody<'/api/import/batches/{batch_id}/acknowledge'>>,
    Required<ServerBody<'/api/import/batches/{batch_id}/acknowledge'>>>>()
}

export async function responses() {
  const home = await api.get('/api/home')
  exactly<HomeOut>()(home, true)
  exactly<Notice[]>()(await api.get('/api/notices'), true)
  exactly<QueueCounts>()(await api.get('/api/queue/counts'), true)
  exactly<HistoryOut>()(await api.get('/api/events/{event_id}/history', { params: { event_id: 1 } }), true)
  exactly<LoginOut>()(await api.post('/api/login', { name: 'a', password: 'b' }), true)
  exactly<undefined>()(await api.post('/api/logout'), true)
  // @ts-expect-error a field the response does not have
  void home.animals
  // @ts-expect-error the caller cannot choose the response type
  void api.get<{ anything: string }>('/api/home')
}

export function paths() {
  // @ts-expect-error no such path
  void api.get('/api/nope')
  // @ts-expect-error a query string is not part of a path; use `query`
  void api.get('/api/home?week=2026-W51')
  // @ts-expect-error login is POST only
  void api.get('/api/login')
  // @ts-expect-error home is GET only
  void api.post('/api/home')
  // @ts-expect-error the path parameter is required
  void api.get('/api/imports/{job_id}')
}

export function bodies() {
  // @ts-expect-error the field is `name` (this exact mistake once broke every sign-in)
  void api.post('/api/login', { username: 'a', password: 'b' })
  // @ts-expect-error a required field is missing
  void api.post('/api/login', { name: 'a' })
  // @ts-expect-error wrong field type
  void api.post('/api/login', { name: 1, password: 'b' })
  // @ts-expect-error the body is required
  void api.post('/api/login')
  // @ts-expect-error logout takes no body
  void api.post('/api/logout', { name: 'a' })
}

export function queries() {
  void api.get('/api/home', { query: { week: '2026-W51' } })
  // @ts-expect-error no such query parameter
  void api.get('/api/home', { query: { wek: '2026-W51' } })
  // @ts-expect-error wrong parameter type
  void api.get('/api/home', { query: { week: 51 } })
  // @ts-expect-error this route has no query parameters
  void api.get('/api/status', { query: { week: '2026-W51' } })
}
