import { t } from '../i18n'
import { IS_DEMO } from './flag'
import './demo.css'

const LOGINS = ['ranger', 'range_officer', 'protection', 'admin'] as const
const PASSWORD = 'demo1234'

/** Lists the demo accounts on the login page; a click fills in the form. Renders nothing in the real product. */
export function DemoLogins({ onPick }: { onPick(name: string, password: string): void }) {
  if (!IS_DEMO) return null
  return (
    <section className="demo-logins" aria-labelledby="demo-logins-title">
      <h2 id="demo-logins-title" className="t-label">{t('demo.logins_title')}</h2>
      <p className="t-small">{t('demo.logins_hint', { password: PASSWORD })}</p>
      <ul className="demo-logins__list">
        {LOGINS.map((name) => (
          <li key={name}>
            <button type="button" className="demo-logins__pick" onClick={() => onPick(name, PASSWORD)}>
              {t('demo.use_login', { name })}
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}
