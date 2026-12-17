import { Plus, X } from 'lucide-react'
import type { Suggestion } from '../api/types'
import { useT } from '../i18n/useT'
import { Kbd } from '../ui/Kbd'
import { LabelName } from './LabelName'

/** Ranked model suggestions. Nothing is pre-ticked; the score is a muted hint, never a
 * probability. A suggestion marked Wrong is struck through and cannot be ticked. */
export function SuggestionList({ suggestions, ticked, wrong, focused, added, disabled,
                                 onToggle, onFocus, onAdd, onRemoveAdded }: {
  suggestions: Suggestion[]
  ticked: Set<number>
  wrong: Set<number>
  focused: number
  added: string[]
  disabled: boolean
  onToggle: (id: number) => void
  onFocus: (index: number) => void
  onAdd: () => void
  onRemoveAdded: (label: string) => void
}) {
  const t = useT()
  return (
    <div className="flex flex-col gap-1.5">
      <ul className="flex flex-col gap-1.5">
        {suggestions.map((s, i) => {
          const isWrong = wrong.has(s.id)
          const isTicked = ticked.has(s.id) && !isWrong
          return (
            <li key={s.id}>
              <label onMouseEnter={() => onFocus(i)}
                     className={`flex min-h-12 cursor-pointer items-center gap-3 rounded-lg border px-3 py-2 transition-colors duration-100 ${
                       isTicked ? 'border-accent/50 bg-accent-soft'
                         : i === focused ? 'border-line-strong bg-surface-2' : 'border-line bg-surface'} ${
                       isWrong ? 'cursor-not-allowed border-dashed opacity-60' : 'hover:border-accent/40'}`}>
                <input type="checkbox" className="size-5 shrink-0 accent-accent" checked={isTicked}
                       disabled={disabled || isWrong} onChange={() => onToggle(s.id)}
                       onFocus={() => onFocus(i)} />
                <span className={`min-w-0 flex-1 ${isWrong ? 'line-through decoration-protect/70' : ''} ${isTicked ? 'font-medium' : ''}`}>
                  <LabelName label={s.label} />
                </span>
                <span className="flex shrink-0 flex-col items-end gap-1">
                  <span title={t('model_score_hint')} className="cursor-help text-xs tabular-nums text-muted">
                    {s.score.toFixed(2)}
                  </span>
                  <span aria-hidden className="h-1 w-10 overflow-hidden rounded-full bg-line">
                    <span className="block h-full rounded-full bg-muted/50" style={{ width: `${Math.max(0, Math.min(1, s.score)) * 100}%` }} />
                  </span>
                </span>
                <Kbd>{i + 1}</Kbd>
              </label>
            </li>)
        })}
        {added.map((label) => (
          <li key={label} className="flex min-h-12 items-center gap-3 rounded-lg border border-accent/50 bg-accent-soft pl-3">
            <Plus aria-hidden className="size-4 shrink-0 text-accent" />
            <span className="min-w-0 flex-1 font-medium text-accent-strong">{label}</span>
            <button type="button" aria-label={`${t('undo')} ${label}`} disabled={disabled}
                    onClick={() => onRemoveAdded(label)}
                    className="grid size-11 place-items-center rounded-md text-muted transition-colors duration-100 hover:text-ink">
              <X aria-hidden className="size-4" />
            </button>
          </li>))}
      </ul>
      <button type="button" onClick={onAdd} disabled={disabled}
              className="flex min-h-11 items-center gap-2 rounded-lg border border-dashed border-line-strong px-3 font-medium text-accent transition-colors duration-100 hover:border-accent/50 hover:bg-accent-tint disabled:opacity-50">
        <Plus aria-hidden className="size-4" />
        {t('add_species')}
        <Kbd className="ml-auto">/</Kbd>
      </button>
    </div>)
}
