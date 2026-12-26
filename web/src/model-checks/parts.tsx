import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import type { ModelChecksOut } from '../api/types'
import { chevronRight } from '../assets/manifest'
import { useSession } from '../auth/SessionProvider'
import { t } from '../i18n'
import { canView, useModelChecks } from './data'
import './model-checks.css'

export function BackLink({ to }: { to: string }) {
  return (
    <Link className="mc-back" to={to}>
      <img src={chevronRight} alt="" aria-hidden="true" />{t('model_checks.back')}
    </Link>
  )
}

/** One line of the design: a name with a note under it, an optional middle, and a value. */
export function Row({ title, note, value, children }:
  { title: ReactNode; note?: ReactNode; value?: ReactNode; children?: ReactNode }) {
  return (
    <div className="mc-row">
      <div className="mc-row__text">
        <p className="mc-row__title">{title}</p>
        {note && <p className="mc-row__note">{note}</p>}
      </div>
      {children}
      {value !== undefined && <p className="mc-row__value">{value}</p>}
    </div>
  )
}

export const FieldNote = () => <p className="mc-field-note" role="note">{t('model_checks.not_field')}</p>

/** Role check, loading and error states shared by the three pages. */
export function WithChecks({ children }: { children: (data: ModelChecksOut) => ReactNode }) {
  const { user } = useSession()
  const allowed = canView(user.role)
  const { data, isPending, isError, refetch } = useModelChecks(allowed)
  if (allowed && data) return <div className="mc">{children(data)}</div>
  return (
    <div className="mc">
      <h1 className="mc-title">{t('model_checks.title')}</h1>
      {!allowed && <p className="mc-sub">{t('model_checks.no_access')}</p>}
      {allowed && isPending && <p role="status" className="mc-sub">{t('model_checks.loading')}</p>}
      {allowed && isError && (
        <p role="alert" className="mc-alert">
          {t('model_checks.error')}{' '}
          <button type="button" className="mc-link" onClick={() => void refetch()}>{t('model_checks.retry')}</button>
        </p>
      )}
    </div>
  )
}

/** A change to the model in use always takes two steps: the button, then this question. */
export function Confirm({ question, yes, busy, onYes, onNo }:
  { question: string; yes: string; busy: string | null; onYes(): void; onNo(): void }) {
  return (
    <div className="mc-confirm" role="group" aria-label={question}>
      <p className="mc-confirm__text">{question}</p>
      <div className="mc-confirm__actions">
        <button type="button" className="mc-link" onClick={onNo} disabled={busy !== null} autoFocus>
          {t('model_checks.confirm_no')}
        </button>
        <button type="button" className="btn mc-primary" onClick={onYes} disabled={busy !== null}>{busy ?? yes}</button>
      </div>
      {busy !== null && <p role="status" className="sr-only">{busy}</p>}
    </div>
  )
}
