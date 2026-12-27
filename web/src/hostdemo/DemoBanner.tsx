import { Link } from 'react-router-dom'
import { t } from '../i18n'
import { IS_DEMO } from './flag'
import './demo.css'

/** The notice shown on every page of the hosted demo, with the link to the photo credits. Renders nothing in the real product. */
export function DemoBanner() {
  if (!IS_DEMO) return null
  return (
    <div className="demo-banner" role="status">
      <span>{t('demo.banner')}</span>
      <Link className="demo-banner__link" to="/credits">{t('demo.credits_link')}</Link>
    </div>
  )
}
