import { Navigate, Outlet, useLocation } from 'react-router'
import { useSession } from '../api/queries'

export function RequireSession() {
  const { data, isPending } = useSession()
  const location = useLocation()
  if (isPending) return null
  if (!data) return <Navigate to={`/login?next=${encodeURIComponent(location.pathname)}`} replace />
  return <Outlet />
}
