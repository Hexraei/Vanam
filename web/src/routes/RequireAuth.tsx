import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../auth/SessionProvider'

export function RequireAuth() {
  const { phase } = useAuth()
  const location = useLocation()
  if (phase === 'unknown') return <div role="status" aria-busy="true" />
  if (phase === 'out') {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />
  }
  return <Outlet />
}
