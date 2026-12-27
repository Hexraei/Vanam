import type { LabelView, Suggestion, SuggestionModel } from '../api/types'
import { t } from '../i18n'
import { labelName, scientificName } from './data'
import type { Draft } from './decision'

const TICKS = 40

/** The design's row of ticks. Decoration only: the score is written next to it. */
function ScoreTicks({ score }: { score: number }) {
  const filled = Math.round(Math.min(1, Math.max(0, score)) * TICKS)
  return (
    <svg className="score-ticks" viewBox="0 0 334 18" preserveAspectRatio="none" aria-hidden="true">
      {Array.from({ length: TICKS }, (_, i) => (
        <rect key={i} x={i * 8.35} y={i % 5 === 0 ? 0 : 8} width="3" height={i % 5 === 0 ? 18 : 10} rx="1"
          className={i >= filled ? 'score-ticks__off' : i < 24 ? 'score-ticks__on' : 'score-ticks__high'} />
      ))}
    </svg>
  )
}

/** The model's name and version; a mock model says so. Null when the server did not say. */
function modelText(model: SuggestionModel | null | undefined): string | null {
  if (!model) return null
  const name = [model.name, model.version].filter((s): s is string => !!s).join(' ')
  if (model.is_mock) return name === '' ? t('review.model_mock_unnamed') : t('review.model_mock', { name })
  if (name === '') return null
  return model.cached ? t('review.model_cached', { name }) : name
}

export function LabelText({ label }: { label: LabelView }) {
  return (
    <>
      <span className="label__name">{labelName(label)}</span>
      {label.common && label.scientific && <i className="label__scientific">{scientificName(label.scientific)}</i>}
    </>
  )
}

/** Ranked suggestions of the model. Nothing starts ticked. */
export function Suggestions({ suggestions, draft, marked, disabled, onTick, onWrong }: {
  suggestions: Suggestion[]; draft: Draft
  /** Index of the suggestion the "not this" key acts on. */
  marked: number
  disabled: boolean
  onTick(index: number): void; onWrong(index: number): void
}) {
  if (suggestions.length === 0) return <p className="review-headline">{t('review.no_suggestion')}</p>
  return (
    <section aria-label={t('review.suggestions')}>
      <p className="t-small review-muted">
        {t('review.model_score', { score: suggestions[0].score.toFixed(2) })}
        {modelText(suggestions[0].model) && <span className="suggestion__model"> · {modelText(suggestions[0].model)}</span>}
      </p>
      <ScoreTicks score={suggestions[0].score} />
      <ul className="suggestions">
        {suggestions.map((s, i) => {
          const wrong = draft.wrong.has(s.id)
          const name = labelName(s.label)
          const cls = ['suggestion', i === 0 && 'suggestion--top', wrong && 'suggestion--wrong',
            suggestions.length > 1 && i === marked && 'suggestion--marked'].filter(Boolean).join(' ')
          return (
            <li key={s.id} className={cls}>
              <label className="suggestion__label">
                <input type="checkbox" checked={draft.ticked.has(s.id)} disabled={disabled || wrong}
                  onChange={() => onTick(i)} />
                {suggestions.length > 1 && i < 9 && <kbd aria-hidden="true">{i + 1}</kbd>}
                <span className="label"><LabelText label={s.label} /></span>
                {i > 0 && <span className="suggestion__score">{s.score.toFixed(2)}</span>}
              </label>
              <button type="button" className="review-link" disabled={disabled} onClick={() => onWrong(i)}
                aria-label={t(wrong ? 'review.take_back_label' : 'review.not_this_label', { name })}>
                {t(wrong ? 'review.take_back' : 'review.not_this')}
              </button>
            </li>
          )
        })}
      </ul>
      <p className="t-small review-muted">{t('review.score_hint')}</p>
    </section>
  )
}
