import {
  createContext, useCallback, useContext, useEffect, useMemo, useRef, useState,
  type ReactNode,
} from 'react'
import { useNavigate, useLocation } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, isSessionLost, setOnUnauthorized } from '../api/client'
import { clearToken, getToken, setToken } from '../api/token'
import type { User } from '../api/types'

const SESSION_KEY = ['session'] as const
/**
 * How often a signed-in page asks whether its session still exists. /api/status does not count as
 * activity on the server, so this never keeps an unattended session alive: it is what locks the
 * screen soon after the server has ended the session (idle limit or longest session).
 */
export const STATUS_POLL_MS = 30_000

// The probe and the login hand-off must not trigger the session-ended handler.
const loadSession = () => api.get('/api/status', { suppressUnauthorized: true })

// Once signed in, a 401 on a refresh ends the session like any other call.
const refreshSession = () => api.get('/api/status')

type Phase = 'unknown' | 'in' | 'out'

interface AuthApi {
  phase: Phase
  /** True after the server refused a call made while signed in; cleared by the next sign-in. */
  sessionEnded: boolean
  /** True when the last sign-out never got through to the server; cleared by the next sign-in. */
  signOutFailed: boolean
  /** Keeps the token from a successful login POST and loads the session with it. */
  signIn(token: string): Promise<void>
  logout(): Promise<void>
}
const AuthContext = createContext<AuthApi | null>(null)

export interface SessionValue {
  user: User
  /** Null while the server does not say. */
  projectName: string | null
  mock: boolean
  modelsMissing: boolean
  /** Detection events waiting for review that this role may see. */
  pending: number
  logout(): Promise<void>
}
const SessionContext = createContext<SessionValue | null>(null)

export function useAuth(): AuthApi {
  const v = useContext(AuthContext)
  if (!v) throw new Error('useAuth must be used inside SessionProvider')
  return v
}

/** Only valid under RequireAuth (a signed-in tree). */
export function useSession(): SessionValue {
  const v = useContext(SessionContext)
  if (!v) throw new Error('useSession needs a signed-in session')
  return v
}

/**
 * Re-reads the session facts (mock run) and the notices each time other data arrives; pass that
 * query's `dataUpdatedAt`, and `view` when one component shows several queries in turn.
 */
export function useSessionRefresh(dataUpdatedAt: number, view: string | null = null): void {
  const queryClient = useQueryClient()
  useEffect(() => {
    if (dataUpdatedAt === 0) return
    void queryClient.invalidateQueries({ queryKey: SESSION_KEY })
    void queryClient.invalidateQueries({ queryKey: ['notices'] })
  }, [dataUpdatedAt, view, queryClient])
}

/** Mounted only while signed in, so signing out unmounts its query observer. */
function SessionLoader({ logout, onReplaced, children }:
  { logout(): Promise<void>; onReplaced(): void; children: ReactNode }) {
  const { data } = useQuery({
    queryKey: SESSION_KEY, queryFn: refreshSession, staleTime: Infinity,
    refetchInterval: STATUS_POLL_MS, refetchIntervalInBackground: true,
  })
  // The cookie is shared by all tabs: when somebody else signs in in another tab, this one must
  // not go on under the new name.
  const firstUser = useRef<number | undefined>(undefined)
  const userId = data?.user.id
  useEffect(() => {
    if (userId === undefined) return
    firstUser.current ??= userId
    if (firstUser.current !== userId) onReplaced()
  }, [userId, onReplaced])
  const value = useMemo<SessionValue | null>(() => data ? {
    user: data.user,
    projectName: data.project_name ?? null,
    mock: data.mock,
    modelsMissing: data.models_missing ?? false,
    pending: data.pending,
    logout,
  } : null, [data, logout])
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const location = useLocation()
  // The token lives in this tab only, so a tab without one is signed out: nothing to ask.
  const [phase, setPhase] = useState<Phase>(() => (getToken() === null ? 'out' : 'unknown'))
  const [sessionEnded, setSessionEnded] = useState(false)
  const [signOutFailed, setSignOutFailed] = useState(false)
  const phaseRef = useRef<Phase>(phase)
  const pathRef = useRef(location.pathname)
  useEffect(() => { pathRef.current = location.pathname }, [location.pathname])

  const setBoth = useCallback((p: Phase) => { phaseRef.current = p; setPhase(p) }, [])

  // After a reload: does the session still exist? A 401 here is simply "logged out".
  useEffect(() => {
    if (phaseRef.current !== 'unknown') return
    let live = true
    queryClient.fetchQuery({ queryKey: SESSION_KEY, queryFn: loadSession, staleTime: Infinity, retry: false })
      .then(() => { if (live && phaseRef.current === 'unknown') setBoth('in') },
        () => { if (live && phaseRef.current === 'unknown') setBoth('out') })
    return () => { live = false }
  }, [queryClient, setBoth])

  // Nothing from a previous user may remain once signed out. Runs after the observer unmounts.
  useEffect(() => { if (phase === 'out') queryClient.clear() }, [phase, queryClient])

  /** The session is over without the user asking: the server ended it, or another sign-in replaced it. */
  const endSession = useCallback(() => {
    if (phaseRef.current !== 'in') return // only while believing we were signed in
    clearToken()
    setSessionEnded(true)
    setBoth('out')
    void navigate('/login', { replace: true, state: { from: pathRef.current } })
  }, [navigate, setBoth])

  useEffect(() => {
    setOnUnauthorized(endSession)
    return () => setOnUnauthorized(null)
  }, [endSession])

  const signIn = useCallback(async (token: string) => {
    setToken(token)
    await queryClient.fetchQuery({ queryKey: SESSION_KEY, queryFn: loadSession, staleTime: 0, retry: false })
    setSessionEnded(false)
    setSignOutFailed(false)
    setBoth('in')
  }, [queryClient, setBoth])

  const logout = useCallback(async () => {
    let failed = false
    try {
      await api.post('/api/logout', undefined, { suppressUnauthorized: true })
    } catch (e) {
      // Whatever the server said, this browser is done: end the session locally. It may
      // already be over there; after any other answer it may live on until it expires, so say so.
      failed = !isSessionLost(e)
    }
    clearToken()
    setSignOutFailed(failed)
    setSessionEnded(false)
    setBoth('out')
    void navigate('/login', { replace: true })
  }, [navigate, setBoth])

  const auth = useMemo(() => (
    { phase, sessionEnded, signOutFailed, signIn, logout }
  ), [phase, sessionEnded, signOutFailed, signIn, logout])
  return (
    <AuthContext.Provider value={auth}>
      {phase === 'in' ? <SessionLoader logout={logout} onReplaced={endSession}>{children}</SessionLoader> : children}
    </AuthContext.Provider>
  )
}
