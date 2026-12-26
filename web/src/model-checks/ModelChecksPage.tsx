import { Link, useSearchParams } from 'react-router-dom'
import type { CandidateModel, ModelChecksOut, ModelComparison } from '../api/types'
import { formatNumber } from '../home/format'
import { t, tCount } from '../i18n'
import { blockerTexts, dayOf, intervalOf, nameOf, overlaps, pct, shareOf } from './data'
import { MatchBar } from './MatchBar'
import { BackLink, FieldNote, Row, WithChecks } from './parts'
import { CalibrationSection, InUse, LicenceSection, SettingsSection, TimingSection } from './Records'

function difference(ev: ModelComparison): string {
  const d = ev.candidate_result.matched - ev.baseline_result.matched
  if (d === 0) return t('model_checks.difference_same')
  return t(d > 0 ? 'model_checks.difference_more' : 'model_checks.difference_fewer', { n: formatNumber(Math.abs(d)) })
}

/** What was measured, on what, when, how sure, and what it does not mean. */
export function Caveats({ ev }: { ev: ModelComparison }) {
  const { baseline_result: a, candidate_result: b } = ev
  return (
    <div className="mc-caveats">
      <p>{t('model_checks.measured', {
        n: tCount('model_checks.events', b.events, { n: formatNumber(b.events) }), date: dayOf(ev.at),
        baseline: intervalOf(a.ci95), candidate: intervalOf(b.ci95),
      })}</p>
      {overlaps(a, b) && <p>{t('model_checks.overlap')}</p>}
      <p>{t('model_checks.missed', {
        baseline: `${a.labelled_events_missed} / ${a.labelled_events}`,
        candidate: `${b.labelled_events_missed} / ${b.labelled_events}`,
      })}</p>
      <p>{t('model_checks.targets', { min: pct(ev.targets.min_match), drop: (ev.targets.max_drop * 100).toFixed(1) })}</p>
      <p>{t('model_checks.scope')}</p>
    </div>
  )
}

function Comparison({ c, currentId }: { c: CandidateModel; currentId: number | undefined }) {
  const ev = c.evaluation
  const title = t('model_checks.candidate', { name: nameOf(c) })
  if (ev === null) {
    return <Row title={title} note={t(c.role === 'detector' ? 'model_checks.no_comparison_detector' : 'model_checks.no_comparison')} />
  }
  const matched = (r: ModelComparison['candidate_result']) =>
    t('model_checks.matched', { matched: formatNumber(r.matched), n: formatNumber(r.events) })
  const base = ev.baseline
  const baseName = base ? nameOf(base) : t('model_checks.no_previous')
  return (
    <>
      <Row title={t(base && base.id === currentId ? 'model_checks.current' : 'model_checks.baseline', { name: baseName })}
        note={matched(ev.baseline_result)} value={pct(shareOf(ev.baseline_result))}>
        <MatchBar name={baseName} result={ev.baseline_result} baseline={ev.baseline_result} />
      </Row>
      <Row title={title} note={<>{matched(ev.candidate_result)}<br />{difference(ev)}</>}
        value={pct(shareOf(ev.candidate_result))}>
        <MatchBar candidate name={nameOf(c)} result={ev.candidate_result} baseline={ev.baseline_result} />
      </Row>
      <Caveats ev={ev} />
    </>
  )
}

export function Verdict({ c }: { c: CandidateModel }) {
  if (c.active) return <p className="mc-verdict">{t('model_checks.is_active')}</p>
  if (c.blockers.length === 0) return <p className="mc-verdict">{t('model_checks.ready')}</p>
  return (
    <div>
      <p className="mc-verdict mc-verdict--blocked">{t('model_checks.blocked')}</p>
      <ul className="mc-reasons">{blockerTexts(c).map((b) => <li key={b}>{b}</li>)}</ul>
    </div>
  )
}

function Page({ data }: { data: ModelChecksOut }) {
  const [params] = useSearchParams()
  const asked = Number(params.get('candidate'))
  const shown = data.candidates.find((c) => c.id === asked)
    ?? data.candidates.find((c) => c.evaluation !== null) ?? data.candidates[0]
  const others = data.candidates.filter((c) => c !== shown)
  const currentId = data.in_use.find((m) => m.role === shown?.role)?.candidate?.id
  const registered = data.in_use.some((m) => m.kind === 'registered')
  return (
    <>
      <BackLink to="/reports" />
      <h1 className="mc-title">{t('model_checks.title')}</h1>
      <p className="mc-sub">{t('model_checks.sub')}</p>
      <FieldNote />

      <section aria-labelledby="mc-use">
        <h2 id="mc-use" className="t-section">{t('model_checks.in_use_title')}</h2>
        <div className="mc-uses">{data.in_use.map((m) => <InUse key={m.role} model={m} />)}</div>
        {registered && <Link className="mc-link" to="/model-checks/active">{t('model_checks.see_active')}</Link>}
      </section>

      <section aria-labelledby="mc-compare">
        <h2 id="mc-compare" className="t-section">{t('model_checks.compare_title')}</h2>
        <div className="mc-rows">
          <Row title={t('model_checks.test_set')} note={t('model_checks.test_set_hint')}
            value={data.test_events === 0 ? t('model_checks.test_set_none')
              : tCount('model_checks.events', data.test_events, { n: formatNumber(data.test_events) })} />
          {shown ? <Comparison c={shown} currentId={currentId} />
            : <p className="mc-text">{t('model_checks.no_candidates')}</p>}
        </div>
        {shown && <Verdict c={shown} />}
        {others.length > 0 && (
          <nav className="mc-others" aria-label={t('model_checks.others')}>
            {others.map((c) => (
              <Link key={c.id} className="mc-link" to={`/model-checks?candidate=${c.id}`}>
                {t('model_checks.view_candidate', { name: nameOf(c) })}
              </Link>
            ))}
          </nav>
        )}
        <div className="mc-actions">
          <Link className="mc-action" to="/reports">{t('model_checks.to_reports')}</Link>
          {shown && (
            <Link className="btn mc-primary" to={`/model-checks/candidates/${shown.id}`}>
              {t('model_checks.review_release')}
            </Link>
          )}
        </div>
      </section>

      <CalibrationSection cal={data.calibration} />
      <TimingSection data={data} />
      <SettingsSection s={data.settings} />
      <LicenceSection />
    </>
  )
}

export function ModelChecksPage() {
  return <WithChecks>{(data) => <Page data={data} />}</WithChecks>
}
