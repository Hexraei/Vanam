import { Link } from 'react-router-dom'
import { bamboo, cameraTree, elephant, ferns, sdCard, surveyGuides, terrain } from '../assets/manifest'
import { t } from '../i18n'

const LAYERS: ReadonlyArray<readonly [string, string]> = [
  ['terrain', terrain], ['guides', surveyGuides], ['tree', cameraTree],
  ['bamboo', bamboo], ['elephant', elephant], ['ferns', ferns],
]

export function Welcome() {
  return (
    <section className="welcome" aria-labelledby="welcome-title">
      <h1 id="welcome-title" className="welcome__title">{t('home.welcome_title')}</h1>
      <div className="welcome__row">
        <Link to="/import" className="welcome__import">
          <img src={sdCard} alt="" aria-hidden="true" />
          <span>{t('home.import_button')}</span>
          <span aria-hidden="true">{'\u2192'}</span>
        </Link>
        <p className="welcome__body">{t('home.welcome_body')}</p>
      </div>
      <div className="welcome__art" aria-hidden="true">
        <div className="welcome__art-inner">
          {LAYERS.map(([name, src]) => (
            <div key={name} className={`welcome__layer welcome__layer--${name}`}>
              <div className="welcome__bleed"><img src={src} alt="" aria-hidden="true" /></div>
            </div>
          ))}
        </div>
      </div>
    </section>
  )
}
