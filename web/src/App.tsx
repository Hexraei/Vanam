import { SessionProvider } from './auth/SessionProvider'
import { AppRoutes } from './routes'

export function App() {
  return (
    <SessionProvider>
      <AppRoutes />
    </SessionProvider>
  )
}
