import { useSession } from '../auth/SessionProvider'
import { t } from '../i18n'

/** Persistent by design: no dismiss control. Shown once any model run was a mock. */
export function MockBanner() {
  const { mock } = useSession()
  if (!mock) return null
  return (
    <div className="mock-banner" role="status">
      {t('app.mock_banner')}
    </div>
  )
}
