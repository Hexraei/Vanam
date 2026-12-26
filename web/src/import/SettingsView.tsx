import { Link } from 'react-router-dom'
import { t, type CopyKey } from '../i18n'
import { formatNumber } from '../home/format'
import { useImportOptions } from './data'
import { useHeadingFocus } from './useHeadingFocus'
import './import.css'

export function SettingsView() {
  const { data, isPending, isError, refetch } = useImportOptions()
  const heading = useHeadingFocus<HTMLHeadingElement>(false)
  const notSet = t('import.settings_not_set')
  const s = data?.settings
  const rows: Array<[CopyKey, string]> = [
    ['import.settings_project', s?.project_name ?? notSet],
    ['import.settings_folder', s?.project_folder ?? notSet],
    ['import.settings_roots', t(s?.roots_configured ? 'import.settings_roots_yes' : 'import.settings_roots_no')],
    ['import.settings_timezone', s?.timezone ?? notSet],
    ['import.settings_idle', s?.session_idle_minutes != null ? formatNumber(s.session_idle_minutes) : notSet],
    ['import.settings_max', s?.session_max_hours != null ? formatNumber(s.session_max_hours) : notSet],
    ['import.settings_visit_gap', s?.visit_gap_minutes != null ? formatNumber(s.visit_gap_minutes) : notSet],
    ['import.settings_video', s?.video_handling ?? notSet],
    ['import.settings_species', s?.species_list ?? notSet],
  ]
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
            {rows.map(([k, v]) => <div key={k}><dt>{t(k)}</dt><dd>{v}</dd></div>)}
          </dl>
          <p className="t-small">{t('import.settings_later')}</p>
          <p className="t-body">{t('import.settings_unchanged')}</p>
        </section>
      )}
    </div>
  )
}
