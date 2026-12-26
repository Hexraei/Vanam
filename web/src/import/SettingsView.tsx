import { Link } from 'react-router-dom'
import { t } from '../i18n'
import { useCards } from './data'
import { useHeadingFocus } from './useHeadingFocus'
import './import.css'

/** Shows only what the server tells: the other settings are not guessed or shown as "not set". */
export function SettingsView() {
  const { data, isPending, isError, refetch } = useCards()
  const heading = useHeadingFocus<HTMLHeadingElement>(false)
  return (
    <div className="import">
      <Link className="import__back" to="/import">{t('import.back')}</Link>
      <h1 className="t-page-title import__heading" tabIndex={-1} ref={heading}>{t('import.settings_title')}</h1>
      <p className="import__sub">{t('import.settings_intro')}</p>
      {isPending && <p role="status">{t('import.loading')}</p>}
      {isError && (
        <p role="alert" className="import-error">
          {t('import.error')}{' '}
          <button type="button" className="import-link" onClick={() => void refetch()}>{t('import.retry_load')}</button>
        </p>
      )}
      {data && (
        <section className="import-card" aria-label={t('import.settings_title')}>
          <dl className="import-settings">
            <div>
              <dt>{t('import.settings_roots')}</dt>
              <dd>{t(data.import_enabled ? 'import.settings_roots_yes' : 'import.settings_roots_no')}</dd>
            </div>
          </dl>
          <p className="t-small">{t('import.settings_elsewhere')}</p>
          <p className="t-body">{t('import.settings_unchanged')}</p>
        </section>
      )}
    </div>
  )
}
