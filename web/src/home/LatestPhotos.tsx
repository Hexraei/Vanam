import { camera } from '../assets/manifest'
import { t } from '../i18n'
import type { HomeOut } from './data'
import { Time } from './Time'

export function LatestPhotos({ photos }: { photos: HomeOut['latest_photos'] }) {
  return (
    <section className="card latest" aria-labelledby="latest-title">
      <div className="card__head">
        <h2 id="latest-title" className="t-section">{t('home.latest_photos_title')}</h2>
      </div>
      {photos.length === 0 ? (
        <p className="empty">{t('home.empty_photos')}</p>
      ) : (
        <ul className="latest__list">
          {photos.map((p) => (
            <li key={p.camera_code} className="latest__tile">
              <span className="latest__icon"><img src={camera} alt="" aria-hidden="true" /></span>
              <span className="latest__who">
                <span className="latest__name">{p.camera_name ?? p.camera_code}</span>
                {p.camera_name && <span className="latest__code">{p.camera_code}</span>}
              </span>
              <span className="latest__when">
                <Time value={p.last_photo_local} quality={p.time_quality} />
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
