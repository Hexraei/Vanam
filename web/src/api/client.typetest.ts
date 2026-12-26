// Compile-time tests of the API client, checked by `npm run typecheck` (and `npm run build`).
// Nothing here runs. Every @ts-expect-error must stay an error: if the client's types are
// loosened, the unused directive makes tsc fail.
import { api } from './client'
import type { components } from './schema'

type Schemas = components['schemas']
type Equal<A, B> = (<T>() => T extends A ? 1 : 2) extends (<T>() => T extends B ? 1 : 2) ? true : false
/** `exactly<Want>()(value, true)` compiles only when the value's type is exactly Want. */
const exactly = <Want>() => <Got>(got: Got, proof: Equal<Want, Got>) => [got, proof]

export async function responses() {
  const home = await api.get('/api/home')
  exactly<Schemas['HomeOut']>()(home, true)
  exactly<Schemas['Notice'][]>()(await api.get('/api/notices'), true)
  exactly<Schemas['LoginOut']>()(await api.post('/api/auth/login', { name: 'a', password: 'b' }), true)
  exactly<undefined>()(await api.post('/api/auth/logout'), true)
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
  void api.get('/api/auth/login')
  // @ts-expect-error home is GET only
  void api.post('/api/home')
}

export function bodies() {
  // @ts-expect-error the field is `name` (this exact mistake once broke every sign-in)
  void api.post('/api/auth/login', { username: 'a', password: 'b' })
  // @ts-expect-error a required field is missing
  void api.post('/api/auth/login', { name: 'a' })
  // @ts-expect-error wrong field type
  void api.post('/api/auth/login', { name: 1, password: 'b' })
  // @ts-expect-error the body is required
  void api.post('/api/auth/login')
  // @ts-expect-error logout takes no body
  void api.post('/api/auth/logout', { name: 'a' })
}

export function queries() {
  void api.get('/api/home', { query: { week: '2026-W51' } })
  // @ts-expect-error no such query parameter
  void api.get('/api/home', { query: { wek: '2026-W51' } })
  // @ts-expect-error wrong parameter type
  void api.get('/api/home', { query: { week: 51 } })
  // @ts-expect-error this route has no query parameters
  void api.get('/api/session', { query: { week: '2026-W51' } })
}
