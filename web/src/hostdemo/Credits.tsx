import { Link } from 'react-router-dom'
import { t, type CopyKey } from '../i18n'
import { DemoBanner } from './DemoBanner'
import { IS_DEMO } from './flag'
import photos from './photos.json'
import './demo.css'

interface Photo { id: number; card: string; file: string; author: string; licence: string; url: string }

const CARDS = ['A', 'B', 'C', 'D'] as const

/** The list of who took each demo picture, under which licence, and where it came from. Demo build only. */
export function Credits() {
  if (!IS_DEMO) return null
  return (
    <div className="demo-credits">
      <DemoBanner />
      <main id="main" className="demo-credits__main">
        <h1 className="t-page-title">{t('demo.credits_title')}</h1>
        <p className="t-body">{t('demo.credits_intro')}</p>
        <p><Link to="/login">{t('demo.credits_back')}</Link></p>
        {CARDS.map((card) => (
          <section key={card} aria-labelledby={`credits-${card}`}>
            <h2 id={`credits-${card}`} className="t-section">{t(`demo.credits_card_${card}` as CopyKey)}</h2>
            <ul className="demo-credits__list">
              {(photos as Photo[]).filter((p) => p.card === card).map((p) => (
                <li key={p.id} className="demo-credits__item">
                  <img className="demo-credits__thumb" src={`/api/frames/${p.id}/thumb`} alt="" loading="lazy" />
                  <div>
                    <strong>{t('demo.credits_item', { n: p.id, file: p.file })}</strong>
                    <div>{t('demo.credits_author', { author: p.author })}</div>
                    <div>{t('demo.credits_licence', { licence: p.licence })}</div>
                    <div><a href={p.url} target="_blank" rel="noopener noreferrer">{t('demo.credits_source')}</a></div>
                  </div>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </main>
    </div>
  )
}
