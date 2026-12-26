import { t } from '../i18n'
import { IS_DEMO } from './flag'
import './demo.css'

/** The notice shown on every page of the hosted demo. Renders nothing in the real product. */
export function DemoBanner() {
  if (!IS_DEMO) return null
  return <div className="demo-banner" role="status">{t('demo.banner')}</div>
}
