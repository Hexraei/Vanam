import type { Calibration, ModelChecksOut, ModelInUse, TimingRecord } from '../api/types'
import { formatNumber } from '../home/format'
import { t, tCount, type CopyKey } from '../i18n'
import { dayOf, intervalOf, nameOf, pct, roleName } from './data'

const KIND: Record<ModelInUse['kind'], CopyKey> = {
  mock: 'model_checks.kind_mock', stock: 'model_checks.kind_stock', package: 'model_checks.kind_package',
  registered: 'model_checks.kind_unknown', unknown: 'model_checks.kind_unknown',
}

export function InUse({ model }: { model: ModelInUse }) {
  const run = model.last_run
  const when = { date: dayOf(model.activated_at), name: model.activated_by ?? '' }
  return (
    <div className="mc-use">
      <h3 className="mc-use__role">{roleName(model.role)}</h3>
      <p className="mc-use__name">{model.candidate ? nameOf(model.candidate) : t(KIND[model.kind])}</p>
      {model.kind === 'registered' && (
        <p className="mc-row__note">
          {t(model.activated_by ? 'model_checks.activated_by' : 'model_checks.activated', when)}
        </p>
      )}
      {model.weights_configured === false && <p className="mc-row__note">{t('model_checks.weights_missing')}</p>}
      <p className="mc-row__note">
        {run === null ? t('model_checks.last_run_none')
          : t(run.is_mock ? 'model_checks.last_run_mock' : 'model_checks.last_run',
            { name: run.name, version: run.version ?? '', date: dayOf(run.at) })}
      </p>
    </div>
  )
}

function Facts({ rows }: { rows: ReadonlyArray<readonly [CopyKey, string]> }) {
  return (
    <dl className="mc-facts">
      {rows.map(([key, value]) => <div key={key}><dt>{t(key)}</dt><dd>{value}</dd></div>)}
    </dl>
  )
}

export function CalibrationSection({ cal }: { cal: Calibration }) {
  return (
    <section className="mc-section" aria-labelledby="mc-cal">
      <h2 id="mc-cal" className="t-section">{t('model_checks.calibration_title')}</h2>
      {cal.state !== 'ok'
        ? <p className="mc-text">{t(cal.state === 'none' ? 'model_checks.calibration_none' : 'model_checks.calibration_unreadable')}</p>
        : (
          <>
            <Facts rows={[
              ['model_checks.calibration_model', t('model_checks.named', { name: cal.model, version: cal.version })],
              ['model_checks.calibration_limit', String(cal.limit)],
              ['model_checks.calibration_sample', t('model_checks.calibration_sample_value',
                { misses: formatNumber(cal.sample_misses), n: formatNumber(cal.sample_size) })],
              ['model_checks.calibration_interval', cal.ci95 ? intervalOf(cal.ci95) : t('model_checks.no_previous')],
              ['model_checks.calibration_approved', t('model_checks.calibration_approved_value',
                { name: cal.approved_by, date: dayOf(cal.approved_at) })],
            ]} />
            <p className="mc-row__note">{t('model_checks.calibration_scope')}</p>
          </>
        )}
    </section>
  )
}

const secs = (n: number) => n.toFixed(1)

function Timing({ r }: { r: TimingRecord }) {
  return (
    <li className="mc-timing">
      <p className="mc-row__title">{t('model_checks.timings_head', {
        date: dayOf(r.at), platform: r.platform,
        images: tCount('model_checks.timings_images', r.images, { n: formatNumber(r.images) }),
      })}</p>
      <p className="mc-row__note">{t('model_checks.timings_models', { detector: r.detector, classifier: r.classifier })}</p>
      <p className="mc-row__note">{t('model_checks.timings_values', {
        load: secs(r.load_seconds), detect: secs(r.detect_seconds), classify: secs(r.classify_seconds),
        crops: formatNumber(r.crops), errors: formatNumber(r.detect_errors + r.classify_errors),
      })}</p>
      {r.is_mock && <p className="mc-warn">{t('model_checks.timings_mock')}</p>}
    </li>
  )
}

export function TimingSection({ data }: { data: ModelChecksOut }) {
  const bad = data.benchmarks_unreadable
  return (
    <section className="mc-section" aria-labelledby="mc-timings">
      <h2 id="mc-timings" className="t-section">{t('model_checks.timings_title')}</h2>
      {data.benchmarks.length === 0 ? <p className="mc-text">{t('model_checks.timings_none')}</p> : (
        <>
          <ul className="mc-list">{data.benchmarks.map((r, i) => <Timing key={i} r={r} />)}</ul>
          <p className="mc-row__note">{t('model_checks.timings_scope')}</p>
        </>
      )}
      {bad > 0 && <p className="mc-row__note">{tCount('model_checks.timings_unreadable', bad, { n: bad })}</p>}
    </section>
  )
}

export function SettingsSection({ s }: { s: ModelChecksOut['settings'] }) {
  const show = (v: number | null, as: (n: number) => string = String) => (v === null ? t('model_checks.not_configured') : as(v))
  return (
    <section className="mc-section" aria-labelledby="mc-settings">
      <h2 id="mc-settings" className="t-section">{t('model_checks.settings_title')}</h2>
      <p className="mc-row__note">{t('model_checks.settings_intro')}</p>
      <Facts rows={[
        ['model_checks.set_event_gap', show(s.event_gap_seconds, (n) => t('model_checks.seconds', { n }))],
        ['model_checks.set_buffer', show(s.split_buffer_hours, (n) => t('model_checks.hours', { n }))],
        ['model_checks.set_test', show(s.split_test_frozen, pct)],
        ['model_checks.set_calibration', show(s.split_calibration, pct)],
        ['model_checks.set_classify', show(s.classify_min_conf)],
        ['model_checks.set_archive', show(s.archive_empty_max_conf)],
        ['model_checks.set_placeholders', t(s.placeholders_accepted ? 'model_checks.yes' : 'model_checks.no')],
      ]} />
    </section>
  )
}

export const LicenceSection = () => (
  <section className="mc-section" aria-labelledby="mc-licences">
    <h2 id="mc-licences" className="t-section">{t('model_checks.licences_title')}</h2>
    <p className="mc-text">{t('model_checks.licences_body')}</p>
  </section>
)
