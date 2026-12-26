import { useSession } from '../auth/SessionProvider'
import { t } from '../i18n'

/** Persistent by design: no dismiss control. Shown while the latest model run is a mock. */
export function MockBanner() {
  const { mockRunId } = useSession()
  if (mockRunId === null) return null
  return (
    <div className="mock-banner" role="status">
      {t('app.mock_banner')}
    </div>
  )
}
