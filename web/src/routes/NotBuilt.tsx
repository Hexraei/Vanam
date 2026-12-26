import { t, type CopyKey } from '../i18n'

/**
 * Shown for sections that are not built yet. Loads no data. Without a title key it shows
 * only the generic message, so it reveals nothing about the section.
 */
export function NotBuilt({ titleKey }: { titleKey?: CopyKey }) {
  return (
    <div>
      <h1 className="t-page-title">{titleKey ? t(titleKey) : t('nav.not_built')}</h1>
      {titleKey && <p className="t-label">{t('nav.not_built')}</p>}
      <p className="t-body">{t('nav.not_built_body')}</p>
    </div>
  )
}
