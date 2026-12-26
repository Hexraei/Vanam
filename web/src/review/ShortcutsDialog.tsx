import { rangerSurvey } from '../assets/manifest'
import { t, type CopyKey } from '../i18n'
import { Modal } from './Modal'

const KEYS: ReadonlyArray<readonly [string, CopyKey]> = [
  ['← →', 'review.keys_browse'], ['A', 'review.accept'], ['C', 'review.change'],
  ['1-9', 'review.keys_tick'], ['R', 'review.keys_not_this'], ['E', 'review.nothing_there'],
  ['S', 'review.set_aside'], ['U', 'review.undo'], ['B', 'review.keys_boxes'], ['Z', 'review.keys_zoom'],
  ['Esc', 'review.keys_back'],
]

export function ShortcutsDialog({ onClose }: { onClose(): void }) {
  return (
    <Modal label={t('review.keys_button')} className="guide" onClose={onClose}>
      <header className="guide__head">
        <div>
          <h2 className="guide__title">{t('nav.field_guide')}</h2>
          <p className="t-body review-muted">{t('nav.ranger_review')}</p>
        </div>
        <img src={rangerSurvey} alt="" aria-hidden="true" />
      </header>
      <dl className="guide__keys">
        {KEYS.map(([key, text]) => <div key={key}><dt>{key}</dt><dd>{t(text)}</dd></div>)}
      </dl>
      <div className="guide__foot">
        <button type="button" className="btn review-btn" onClick={onClose}>{t('review.close')}</button>
      </div>
    </Modal>
  )
}
