import type { VisitRow, VisitsBatchesOut, VisitsOut } from '../api/types'
import { formatNumber } from '../home/format'
import { t, tCount, type CopyKey } from '../i18n'
import { labelName, score, visitNumber } from './data'
import { Photo } from './Photo'

const CARD: Record<'animal' | 'person' | 'vehicle', CopyKey> = {
  animal: 'visits.card_animal', person: 'visits.card_person', vehicle: 'visits.card_vehicle',
}

/** Figma "Detection results": the strongest detection of each visit. */
export function Detections({ rows, out, settings }: {
  rows: VisitRow[]; out: VisitsOut; settings: VisitsBatchesOut['settings']
}) {
  const s = out.summary
  const n = formatNumber
  const found = [t('visits.summary_animal', { n: n(s.animal) })]
  if (s.person !== undefined) found.push(t('visits.summary_person', { n: n(s.person) }))
  if (s.vehicle !== undefined) found.push(t('visits.summary_vehicle', { n: n(s.vehicle) }))
  return (
    <>
      {rows.length === 0 ? <p className="visits-quiet">{t('visits.detections_none')}</p> : (
        <ul className="visits-results">
          {rows.map((v) => v.best && (
            <li key={v.event_id}>
              <Photo frameId={v.best.frame_id} viewable={v.best.viewable} boxes={[v.best.bbox]} full fit="contain"
                alt={t(CARD[v.best.category], { n: visitNumber(v.number) })} />
              <p className="visits-results__line">
                <span>{t(CARD[v.best.category], { n: visitNumber(v.number) })}</span>
                <span className="visits-figure">{score(v.best.score)}</span>
              </p>
            </li>
          ))}
        </ul>
      )}
      <div className="visits-line">
        <div>
          <p>{tCount('visits.summary_visits', s.visits, { n: n(s.visits) })}</p>
          {s.no_animal > 0 && <p className="t-small visits-quiet">{tCount('visits.summary_no_animal', s.no_animal, { n: n(s.no_animal) })}</p>}
          {s.unchecked > 0 && <p className="t-small visits-quiet">{tCount('visits.summary_unchecked', s.unchecked, { n: n(s.unchecked) })}</p>}
        </div>
        <p className="visits-figure">{found.join(' \u00b7 ')}</p>
      </div>
      <div className="visits-line">
        <div>
          <p>{t('visits.area_title')}</p>
          <p className="t-small visits-quiet">{t('visits.area_body')}</p>
        </div>
        <p className="visits-area">{[settings.country, settings.admin1].filter(Boolean).join(', ')}</p>
      </div>
    </>
  )
}

/** Figma "Species suggestions": the combined suggestion of each visit beside its first photos. */
export function Species({ rows, out }: { rows: VisitRow[]; out: VisitsOut }) {
  return (
    <>
      {rows.length === 0 ? <p className="visits-quiet">{t('visits.species_none')}</p> : (
        <ul className="visits-species">
          {rows.map((v) => {
            const [top, ...others] = v.suggestions
            const n = visitNumber(v.number)
            return top && (
              <li key={v.event_id} className="visits-species__row">
                <div className="visits-species__photos">
                  {v.frames.map((f, i) => (
                    <div key={f.frame_id}>
                      <Photo frameId={f.frame_id} viewable={f.viewable} alt={t('visits.photo_alt', { i: i + 1, n })} />
                      <p className="t-small visits-quiet">{f.label_score === null ? '\u2013' : score(f.label_score)}</p>
                    </div>
                  ))}
                </div>
                <div className="visits-species__result">
                  <p className="t-small visits-quiet">{t('visits.combined', { n })}</p>
                  <h2 className="visits-species__name">
                    <span>{labelName(top)}</span> <span>{score(top.score)}</span>
                  </h2>
                  <p className="visits-species__state">{t(v.uncertain ? 'visits.species_uncertain' : 'visits.species_review')}</p>
                  {others.length > 0 && (
                    <p className="t-small visits-quiet">
                      {t('visits.species_also', { labels: others.map((o) => `${labelName(o)} ${score(o.score)}`).join(', ') })}
                    </p>
                  )}
                </div>
              </li>
            )
          })}
        </ul>
      )}
      <div className="visits-line">
        <div>
          <p>{t('visits.species_required')}</p>
          <p className="t-small visits-quiet">{t('visits.species_required_body')}</p>
        </div>
        <p className="visits-figure">{t('visits.species_count', { n: formatNumber(out.summary.suggested) })}</p>
      </div>
    </>
  )
}
