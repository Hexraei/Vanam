import { useSession } from '../auth/SessionProvider'
import { t } from '../i18n'

/** Persistent by design: no dismiss control. Mock: once any model run was a mock. Missing models:
 *  while the real models' weights are not on this computer. */
export function MockBanner() {
  const { mock, modelsMissing } = useSession()
  return (
    <>
      {modelsMissing && (
        <div className="mock-banner" role="alert">
          {t('app.models_missing_banner')}
        </div>
      )}
      {mock && (
        <div className="mock-banner" role="status">
          {t('app.mock_banner')}
        </div>
      )}
    </>
  )
}
