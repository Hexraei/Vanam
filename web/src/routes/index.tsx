import { Navigate, Route, Routes } from 'react-router-dom'
import { useSession } from '../auth/SessionProvider'
import type { CopyKey } from '../i18n'
import { ArchivePage } from '../archive/ArchivePage'
import { Home } from '../home/Home'
import { ImportPage } from '../import/ImportPage'
import { EventPage } from '../review/EventPage'
import { GridPage } from '../review/GridPage'
import { QueuePage } from '../review/QueuePage'
import { ReviewLayout } from '../review/ReviewLayout'
import { ActiveView } from '../model-checks/ActiveView'
import { ModelChecksPage } from '../model-checks/ModelChecksPage'
import { ReleaseView } from '../model-checks/ReleaseView'
import { Credits } from '../hostdemo/Credits'
import { IS_DEMO } from '../hostdemo/flag'
import { Login } from './Login'
import { NotBuilt } from './NotBuilt'
import { RequireAuth } from './RequireAuth'
import { ReportsPage } from '../reports/ReportsPage'
import { Shell } from '../shell/Shell'
import { VisitsPage } from '../visits/VisitsPage'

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
          <Route path="/import" element={<ImportPage />} />
          <Route path="/import/settings" element={<ImportPage />} />
          <Route path="/import/jobs/:id" element={<ImportPage />} />
          <Route path="/review" element={<ReviewLayout />}>
            <Route index element={<QueuePage />} />
            <Route path="grid" element={<GridPage />} />
            <Route path=":id" element={<EventPage mode="review" />} />
            <Route path="second/:id" element={<EventPage mode="second_review" />} />
          </Route>
          <Route path="/archive/*" element={<ArchivePage />} />
          <Route path="/reports" element={<ReportsPage />} />
          <Route path="/reports/camtrap" element={<ReportsPage />} />
          <Route path="/reports/saved/:id" element={<ReportsPage />} />
          {NOT_BUILT.map(([path, key]) => (
            <Route key={path} path={path} element={<NotBuilt titleKey={key} />} />
          ))}
          <Route path="/visits" element={<VisitsPage />} />
          <Route path="/invite" element={<InviteRoute />} />
          <Route path="/model-checks" element={<ModelChecksPage />} />
          <Route path="/model-checks/active" element={<ActiveView />} />
          <Route path="/model-checks/candidates/:id" element={<ReleaseView />} />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
