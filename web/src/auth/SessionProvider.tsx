import {
  createContext, useCallback, useContext, useEffect, useMemo, useRef, useState,
  type ReactNode,
} from 'react'
import { useNavigate, useLocation } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError, api, setOnUnauthorized } from '../api/client'
import { clearToken, getToken, setToken } from '../api/token'
import type { components } from '../api/schema'
import { useIdleLock } from './useIdleLock'

export type SessionInfo = components['schemas']['SessionInfo']
export type UserOut = components['schemas']['UserOut']

const SESSION_KEY = ['session'] as const
// The probe and the login hand-off must not trigger the session-ended handler.
const loadSession = () => api.get('/api/session', { suppressUnauthorized: true })

// Once signed in, a 401 on a refresh ends the session like any other call.
const refreshSession = () => api.get('/api/session')

type Phase = 'unknown' | 'in' | 'out'

interface AuthApi {
  phase: Phase
  /** True after a 401 on a call made while signed in; cleared by the next sign-in. */
  sessionEnded: boolean
  /** True when the last sign-out never got through to the server; cleared by the next sign-in. */
  signOutFailed: boolean
  /** Keeps the token from a successful login POST and loads the session with it. */
  signIn(token: string): Promise<void>
  logout(): Promise<void>
}
const AuthContext = createContext<AuthApi | null>(null)

export interface SessionValue {
  user: UserOut
  projectName: string
  mockRunId: number | null
  noticesCount: number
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
 * Re-reads the session (mock run, notices count) each time other data arrives; pass that query's
 * `dataUpdatedAt`, and `view` when one component shows several queries in turn. Tied to what the user does, never to a timer: polling would keep an
 * unattended session alive.
 */
export function useSessionRefresh(dataUpdatedAt: number, view: string | null = null): void {
  const queryClient = useQueryClient()
  useEffect(() => {
    if (dataUpdatedAt > 0) void queryClient.invalidateQueries({ queryKey: SESSION_KEY })
  }, [dataUpdatedAt, view, queryClient])
}

/** Mounted only while signed in, so signing out unmounts its query observer. */
function SessionLoader({ logout, onIdle, children }:
  { logout(): Promise<void>; onIdle(): void; children: ReactNode }) {
  const { data } = useQuery({ queryKey: SESSION_KEY, queryFn: refreshSession, staleTime: Infinity })
  useIdleLock(data?.session_idle_minutes ?? null, onIdle)
  const value = useMemo<SessionValue | null>(() => data ? {
    user: data.user,
    projectName: data.project_name,
    mockRunId: data.mock_run_id,
    noticesCount: data.notices_count,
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

  /** The session is over without the user asking: a 401, or no activity for too long. */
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
      await api.post('/api/auth/logout', undefined, { suppressUnauthorized: true })
    } catch (e) {
      // Whatever the server said, this browser is done: end the session locally. A 401 means it
      // was already over; after anything else it may live on until it expires, so say so.
      failed = !(e instanceof ApiError && e.status === 401)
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
      {phase === 'in' ? <SessionLoader logout={logout} onIdle={endSession}>{children}</SessionLoader> : children}
    </AuthContext.Provider>
  )
}
