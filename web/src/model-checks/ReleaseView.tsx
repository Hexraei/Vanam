import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import type { CandidateModel } from '../api/types'
import { useSession } from '../auth/SessionProvider'
import { formatNumber } from '../home/format'
import { t } from '../i18n'
import { ProcessorArt } from './Art'
import { canActivate, describeError, nameOf, pct, pointsOf, roleName, shareOf, useActivate } from './data'
import { Caveats, Verdict } from './ModelChecksPage'
import { BackLink, Confirm, FieldNote, Row, WithChecks } from './parts'

function Labels({ c }: { c: CandidateModel }) {
  const rows = c.evaluation?.per_label ?? []
  if (rows.length === 0) return null
  return (
    <section className="mc-section" aria-labelledby="mc-labels">
      <h2 id="mc-labels" className="t-section">{t('model_checks.labels_title')}</h2>
      <table className="mc-table">
        <caption>{t('model_checks.labels_caption')}</caption>
        <thead>
          <tr>
            <th scope="col">{t('model_checks.col_label')}</th>
            <th scope="col">{t('model_checks.col_found')}</th>
            <th scope="col">{t('model_checks.col_missed')}</th>
            <th scope="col">{t('model_checks.col_extra')}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.label}>
              <th scope="row">{r.label}</th>
              <td>{formatNumber(r.found)}</td><td>{formatNumber(r.missed)}</td><td>{formatNumber(r.extra)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}

function Release({ c }: { c: CandidateModel }) {
  const { user } = useSession()
  const navigate = useNavigate()
  const activate = useActivate()
  const [asking, setAsking] = useState(false)
  const [asked, setAsked] = useState(false) // the question was closed: focus goes back to the button
  const ev = c.evaluation
  const ready = c.blockers.length === 0 && ev !== null
  const admin = canActivate(user.role)
  const close = () => { setAsking(false); setAsked(true) }
  const run = () => {
    if (ev === null) return
    activate.mutate({ candidateId: c.id, evaluationId: ev.id }, {
      onSuccess: () => navigate(`/model-checks/active?role=${c.role}`, { state: { activated: true } }),
      onError: close,
    })
  }
  return (
    <>
      <BackLink to={`/model-checks?candidate=${c.id}`} />
      <h1 className="mc-title">{t('model_checks.release_title')}</h1>
      <p className="mc-sub">{t('model_checks.release_sub', { name: nameOf(c), role: roleName(c.role) })}</p>
      <FieldNote />
      <div className="mc-release">
        <div className="mc-rows mc-rows--tall">
          <Row title={t('model_checks.release_matched')}
            note={ev ? t('model_checks.release_change',
              { from: pct(shareOf(ev.baseline_result)), to: pct(shareOf(ev.candidate_result)) })
              : t('model_checks.no_comparison')}
            value={ev ? pointsOf(ev.baseline_result, ev.candidate_result) : t('model_checks.release_unmeasured')} />
          {ev && <Caveats ev={ev} />}
          <Row title={t('model_checks.isolation')} note={t('model_checks.isolation_hint')}
            value={t('model_checks.isolation_value')} />
          <Row title={t('model_checks.licence')} note={t('model_checks.licence_hint')}
            value={t(c.licence_reviewed ? 'model_checks.licence_yes' : 'model_checks.licence_no')} />
          <Row title={t('model_checks.activation')} note={t('model_checks.activation_hint')}
            value={t(c.active ? 'model_checks.activation_active'
              : ready ? 'model_checks.activation_waiting' : 'model_checks.activation_blocked')} />
          <Verdict c={c} />
          {activate.isError && <p role="alert" className="mc-alert">{describeError(activate.error)}</p>}
          {ready && !admin && <p className="mc-row__note">{t('model_checks.admin_only')}</p>}
          {asking && ready ? (
            <Confirm question={t('model_checks.confirm_activate', { name: nameOf(c) })} yes={t('model_checks.confirm_yes')}
              busy={activate.isPending ? t('model_checks.activating') : null} onYes={run} onNo={close} />
          ) : (
            <div className="mc-actions">
              <Link className="mc-action" to="/model-checks">{t('model_checks.keep')}</Link>
              {ready && admin && (
                <button type="button" className="btn mc-primary" autoFocus={asked}
                  onClick={() => { activate.reset(); setAsking(true) }}>
                  {t('model_checks.activate')}
                </button>
              )}
            </div>
          )}
        </div>
        <ProcessorArt />
      </div>
      <Labels c={c} />
    </>
  )
}

export function ReleaseView() {
  const id = Number(useParams().id)
  return (
    <WithChecks>
      {(data) => {
        const c = data.candidates.find((x) => x.id === id)
        return c ? <Release key={c.id} c={c} /> : (
          <>
            <BackLink to="/model-checks" />
            <h1 className="mc-title">{t('model_checks.release_title')}</h1>
            <p className="mc-sub">{t('model_checks.not_found')}</p>
          </>
        )
      }}
    </WithChecks>
  )
}
