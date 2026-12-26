import { useState } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router-dom'
import type { ModelChecksOut, ModelInUse, ModelName } from '../api/types'
import { useSession } from '../auth/SessionProvider'
import { formatNumber } from '../home/format'
import { t } from '../i18n'
import { useHeadingFocus } from '../import/useHeadingFocus'
import { CrossingArt } from './Art'
import { canActivate, dayOf, describeError, nameOf, pct, shareOf, useRollback } from './data'
import { BackLink, Confirm, FieldNote, Row, WithChecks } from './parts'

function measured(data: ModelChecksOut, m: ModelName | null) {
  const ev = data.candidates.find((c) => c.id === m?.id)?.evaluation
  if (!ev || ev.withdrawn) return { value: t('model_checks.release_unmeasured'), note: null }
  const r = ev.candidate_result
  return {
    value: pct(shareOf(r)),
    note: t('model_checks.release_measured',
      { matched: formatNumber(r.matched), n: formatNumber(r.events), date: dayOf(ev.at) }),
  }
}

function Active({ data, model, current }: { data: ModelChecksOut; model: ModelInUse; current: ModelName }) {
  const { user } = useSession()
  const rollback = useRollback()
  const [asking, setAsking] = useState(false)
  const arrived = (useLocation().state as { activated?: boolean } | null)?.activated === true
  const heading = useHeadingFocus<HTMLHeadingElement>(arrived)
  const now = measured(data, current)
  const before = measured(data, model.previous)
  const admin = canActivate(user.role)
  return (
    <>
      <h1 className="mc-title" tabIndex={-1} ref={heading}>{t('model_checks.active_title', { name: nameOf(current) })}</h1>
      <p className="mc-sub" role="status">
        {t(model.activated_by ? 'model_checks.activated_by' : 'model_checks.activated',
          { date: dayOf(model.activated_at), name: model.activated_by ?? '' })}
      </p>
      <FieldNote />
      <div className="mc-rows">
        <Row title={t('model_checks.local_release')} value={now.value}
          note={<>{nameOf(current)}{now.note && <><br />{now.note}</>}</>} />
        <Row title={t('model_checks.previous_release')} value={model.previous ? before.value : undefined}
          note={model.previous
            ? <>{t('model_checks.available_rollback', { name: nameOf(model.previous) })}{before.note && <><br />{before.note}</>}</>
            : t('model_checks.no_previous')} />
      </div>
      <CrossingArt />
      {rollback.isError && <p role="alert" className="mc-alert">{describeError(rollback.error)}</p>}
      {model.previous && !admin && <p className="mc-row__note">{t('model_checks.rollback_admin_only')}</p>}
      {asking && model.previous ? (
        <Confirm question={t('model_checks.confirm_rollback', { name: nameOf(model.previous) })}
          yes={t('model_checks.confirm_rollback_yes')} busy={rollback.isPending ? t('model_checks.rolling_back') : null}
          onYes={() => rollback.mutate({ role: model.role, activeId: current.id }, {
            onSuccess: () => heading.current?.focus(), onSettled: () => setAsking(false),
          })}
          onNo={() => setAsking(false)} />
      ) : (
        <div className="mc-actions">
          {model.previous && admin ? (
            <button type="button" className="mc-action" onClick={() => { rollback.reset(); setAsking(true) }}>
              {t('model_checks.roll_back')}
            </button>
          ) : <span />}
          <Link className="btn mc-primary" to="/import">{t('model_checks.new_import')}</Link>
        </div>
      )}
    </>
  )
}

export function ActiveView() {
  const [params] = useSearchParams()
  return (
    <WithChecks>
      {(data) => {
        const registered = data.in_use.filter((m) => m.candidate !== null)
        const model = registered.find((m) => m.role === params.get('role')) ?? registered[0]
        return (
          <>
            <BackLink to="/model-checks" />
            {model?.candidate ? <Active data={data} model={model} current={model.candidate} /> : (
              <>
                <h1 className="mc-title">{t('model_checks.active_none')}</h1>
                <p className="mc-sub">{t('model_checks.active_none_body')}</p>
              </>
            )}
          </>
        )
      }}
    </WithChecks>
  )
}
