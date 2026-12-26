import { useLocation, useParams } from 'react-router-dom'
import { useSession } from '../auth/SessionProvider'
import { t } from '../i18n'
import { CamtrapPreview } from './CamtrapPreview'
import { canUseReports } from './data'
import { Head } from './parts'
import { RangePreview } from './RangePreview'
import { SavedReport } from './SavedReport'
import './reports.css'

export function ReportsPage() {
  const { pathname } = useLocation()
  const { id } = useParams()
  const { user } = useSession()
  if (!canUseReports(user.role)) {
    return <div className="reports"><Head title="nav.reports" /><p className="t-body">{t('reports.role_note')}</p></div>
  }
  if (pathname === '/reports/camtrap') return <CamtrapPreview />
  if (pathname.startsWith('/reports/saved/')) return <SavedReport id={id} />
  return <RangePreview />
}
