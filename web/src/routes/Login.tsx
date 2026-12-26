import { useRef, useState, type FormEvent } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { api, ApiError } from '../api/client'
import { clearToken } from '../api/token'
import { useAuth } from '../auth/SessionProvider'
import { t, type CopyKey } from '../i18n'
import { logo } from '../assets/manifest'
import { DemoBanner } from '../hostdemo/DemoBanner'
import { DemoLogins } from '../hostdemo/DemoLogins'
import { isKnownPath } from './paths'
import '../styles/base.css'
import './login.css'

function errorKey(e: unknown): CopyKey {
  if (e instanceof ApiError) {
    if (e.code === 'account_locked') return 'login.locked'
    if (e.status === 0) return 'login.network'
    if (e.code === 'invalid_credentials') return 'login.failed'
  }
  return 'login.unexpected'
}

interface LoginState { from?: unknown }

export function Login() {
  const { phase, sessionEnded, signOutFailed, signIn } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const state = (location.state ?? {}) as LoginState
  const target = isKnownPath(state.from) ? state.from : '/'
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<CopyKey | null>(null)
  const inFlight = useRef(false)
  const formRef = useRef<HTMLFormElement>(null)

  if (phase === 'in' && !busy) return <Navigate to={target} replace />

  async function onSubmit(ev: FormEvent<HTMLFormElement>) {
    ev.preventDefault()
    if (inFlight.current) return
    inFlight.current = true
    setBusy(true)
    setError(null)
    const form = new FormData(ev.currentTarget)
    clearToken() // a new sign-in replaces whatever this tab held
    try {
      const out = await api.post('/api/login', {
        name: String(form.get('username') ?? ''),
        password: String(form.get('password') ?? ''),
      }, { suppressUnauthorized: true })
      await signIn(out.token)
      void navigate(target, { replace: true })
    } catch (e) {
      setError(errorKey(e))
      const pw = formRef.current?.elements.namedItem('password')
      if (pw instanceof HTMLInputElement) {
        pw.value = ''
        pw.focus() // the submit button is about to lose focus; keep keyboard users in the form
      }
      inFlight.current = false
      setBusy(false)
    }
  }

  function fill(name: string, password: string) {
    const els = formRef.current?.elements
    const u = els?.namedItem('username')
    const p = els?.namedItem('password')
    if (u instanceof HTMLInputElement) u.value = name
    if (p instanceof HTMLInputElement) p.value = password
  }

  return (
    <div className="login-page">
      <div className="login-card">
        <DemoBanner />
        <img className="login-logo" src={logo} alt={t('app.name')} />
        <h1 className="t-page-title">{t('login.title')}</h1>
        {sessionEnded && !error && <p className="login-notice t-small" role="status">{t('session.ended')}</p>}
        {signOutFailed && (
          <p className="login-notice login-notice--warning t-small" role="status">{t('login.sign_out_failed')}</p>
        )}
        <div role="alert">
          {error && <p className="login-error t-small">{t(error)}</p>}
        </div>
        <form ref={formRef} className="login-form" onSubmit={(e) => void onSubmit(e)}>
          <div className="login-field">
            <label className="t-label" htmlFor="login-username">{t('login.username')}</label>
            <input id="login-username" className="login-input" name="username" type="text"
              autoComplete="username" required autoFocus />
          </div>
          <div className="login-field">
            <label className="t-label" htmlFor="login-password">{t('login.password')}</label>
            <input id="login-password" className="login-input" name="password" type="password"
              autoComplete="current-password" required />
          </div>
          <button className="btn btn-primary" type="submit" disabled={busy}>
            {busy ? t('login.signing_in') : t('login.submit')}
          </button>
        </form>
        <DemoLogins onPick={fill} />
      </div>
    </div>
  )
}
