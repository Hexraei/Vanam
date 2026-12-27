import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { useSession } from '../auth/SessionProvider'
import type { CopyKey } from '../i18n'
import { Home } from '../home/Home'
import { EventPage } from '../review/EventPage'
import { GridPage } from '../review/GridPage'
import { QueuePage } from '../review/QueuePage'
import { ReviewLayout } from '../review/ReviewLayout'
import { Credits } from '../hostdemo/Credits'
import { IS_DEMO } from '../hostdemo/flag'
import { Login } from './Login'
import { NotBuilt } from './NotBuilt'
import { RequireAuth } from './RequireAuth'
import { Shell } from '../shell/Shell'

const ArchivePage = lazy(() => import('../archive/ArchivePage').then((m) => ({ default: m.ArchivePage })))
const ImportPage = lazy(() => import('../import/ImportPage').then((m) => ({ default: m.ImportPage })))
const ActiveView = lazy(() => import('../model-checks/ActiveView').then((m) => ({ default: m.ActiveView })))
const ModelChecksPage = lazy(() => import('../model-checks/ModelChecksPage').then((m) => ({ default: m.ModelChecksPage })))
const ReleaseView = lazy(() => import('../model-checks/ReleaseView').then((m) => ({ default: m.ReleaseView })))
const ReportsPage = lazy(() => import('../reports/ReportsPage').then((m) => ({ default: m.ReportsPage })))
const VisitsPage = lazy(() => import('../visits/VisitsPage').then((m) => ({ default: m.VisitsPage })))

const Lazy = ({ children }: { children: React.ReactNode }) => <Suspense fallback={<div role="status" aria-busy="true" />}>{children}</Suspense>

const NOT_BUILT: ReadonlyArray<readonly [string, CopyKey]> = [
  ['/history', 'nav.detection_history'],
  ['/cameras', 'nav.camera_traps'],
  ['/field-guide', 'nav.field_guide'],
]

// Admin-only in a later release; for now it reveals nothing to anyone.
function InviteRoute() {
  const { user } = useSession()
  return <NotBuilt titleKey={user.role === 'admin' ? 'nav.invite_teammate' : undefined} />
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      {IS_DEMO && <Route path="/credits" element={<Credits />} />}
      <Route element={<RequireAuth />}>
        <Route element={<Shell />}>
          <Route path="/" element={<Home />} />
          <Route path="/import" element={<Lazy><ImportPage /></Lazy>} />
          <Route path="/import/settings" element={<Lazy><ImportPage /></Lazy>} />
          <Route path="/import/jobs/:id" element={<Lazy><ImportPage /></Lazy>} />
          <Route path="/review" element={<ReviewLayout />}>
            <Route index element={<QueuePage />} />
            <Route path="grid" element={<GridPage />} />
            <Route path=":id" element={<EventPage mode="review" />} />
            <Route path="second/:id" element={<EventPage mode="second_review" />} />
          </Route>
          <Route path="/archive/*" element={<Lazy><ArchivePage /></Lazy>} />
          <Route path="/reports" element={<Lazy><ReportsPage /></Lazy>} />
          <Route path="/reports/camtrap" element={<Lazy><ReportsPage /></Lazy>} />
          <Route path="/reports/saved/:id" element={<Lazy><ReportsPage /></Lazy>} />
          {NOT_BUILT.map(([path, key]) => (
            <Route key={path} path={path} element={<NotBuilt titleKey={key} />} />
          ))}
          <Route path="/visits" element={<Lazy><VisitsPage /></Lazy>} />
          <Route path="/invite" element={<InviteRoute />} />
          <Route path="/model-checks" element={<Lazy><ModelChecksPage /></Lazy>} />
          <Route path="/model-checks/active" element={<Lazy><ActiveView /></Lazy>} />
          <Route path="/model-checks/candidates/:id" element={<Lazy><ReleaseView /></Lazy>} />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
