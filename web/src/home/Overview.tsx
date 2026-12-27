import { Link } from 'react-router-dom'
import { pawPrintOnLight } from '../assets/manifest'
import { t, tCount } from '../i18n'
import type { HomeOut } from './data'
import { formatDay, formatNumber } from './format'
import { Time } from './Time'

function Stat({ label, value, caption, muted }:
  { label: string; value: string; caption?: string; muted?: boolean }) {
  return (
    <div className="stat">
      <dt className="stat__label">{label}</dt>
      <dd className={muted ? 'stat__value stat__value--muted' : 'stat__value'}>{value}</dd>
      {caption && <dd className="stat__caption">{caption}</dd>}
    </div>
  )
}

export function Overview({ data }: { data: HomeOut }) {
  const { totals, species, events_available: available } = data
  const day = formatDay(data.day)
  const none = t('home.stat_none')
  const unknown = totals.events_time_unknown
  return (
    <section className="card overview" aria-labelledby="overview-title">
      <div className="card__head">
        <h2 id="overview-title" className="t-section">
          {day ? t('home.overview_title', { date: day }) : t('home.overview_heading')}
        </h2>
        <p className="card__meta">{day ? t('home.overview_latest_day') : t('home.no_day')}</p>
      </div>
      <dl className="stats">
        <Stat label={t('home.detection_events')} muted={!available || totals.events === null}
          value={available && totals.events !== null ? formatNumber(totals.events) : none} />
        <Stat label={t('home.species')} caption={t('home.species_caption')}
          muted={!available || totals.species_labels === null}
          value={available && totals.species_labels !== null ? formatNumber(totals.species_labels) : none} />
        <Stat label={t('home.cameras_with_photos')}
          value={t('home.cameras_of', {
            with: formatNumber(totals.cameras_with_photos),
            total: formatNumber(totals.cameras_registered),
          })} />
      </dl>
      {available && unknown !== null && unknown > 0 && (
        <p className="note">{tCount('home.events_time_unknown', unknown, { n: formatNumber(unknown) })}</p>
      )}
      {available && totals.model_empty_events > 0 && (
        <p className="note">
          <Link to="/review?state=model_empty">
            {t('home.model_empty_link', { n: formatNumber(totals.model_empty_events) })}
          </Link>
        </p>
      )}
      {available && species.length > 0 ? (
        <table className="species">
          <caption className="sr-only">{t('home.species_table_title')}</caption>
          <thead>
            <tr>
              <th scope="col">{t('home.col_animal')}</th>
              <th scope="col">{t('home.col_last_location')}</th>
              <th scope="col">{t('home.col_last_seen')}</th>
              <th scope="col" className="species__num">{t('home.col_count')}</th>
            </tr>
          </thead>
          <tbody>
            {species.map((row) => (
              <tr key={row.label}>
                <th scope="row" className="species__name">
                  <span className="species__animal">
                    <span className="paw-tile"><img src={pawPrintOnLight} alt="" aria-hidden="true" /></span>
                    <span className="species__label">
                      {row.label}
                      {row.scientific_name && <em className="species__sci">{row.scientific_name}</em>}
                    </span>
                  </span>
                </th>
                <td className="species__loc">{row.last_location ?? '\u2013'}</td>
                <td><Time value={row.last_seen_local} quality={row.time_quality} /></td>
                <td className="species__num">{formatNumber(row.events)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="empty">{available ? t('home.empty_species') : t('home.empty_events')}</p>
      )}
    </section>
  )
}
