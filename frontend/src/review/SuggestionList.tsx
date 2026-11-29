import { Plus, X } from 'lucide-react'
import type { Suggestion } from '../api/types'
import { useT } from '../i18n/useT'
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
    <div className="flex flex-col gap-1">
      <ul className="flex flex-col gap-1">
        {suggestions.map((s, i) => {
          const isWrong = wrong.has(s.id)
          return (
            <li key={s.id}>
              <label onMouseEnter={() => onFocus(i)}
                     className={`flex min-h-11 cursor-pointer items-center gap-3 rounded-lg border px-3 py-2 ${i === focused ? 'border-accent/40 bg-accent-soft/50' : 'border-transparent'} ${isWrong ? 'opacity-60' : ''}`}>
                <input type="checkbox" className="size-5 accent-accent" checked={ticked.has(s.id) && !isWrong}
                       disabled={disabled || isWrong} onChange={() => onToggle(s.id)}
                       onFocus={() => onFocus(i)} />
                <kbd className="w-4 text-center text-sm text-muted">{i + 1}</kbd>
                <span className={`min-w-0 flex-1 ${isWrong ? 'line-through' : ''}`}>
                  <LabelName label={s.label} />
                </span>
                <span title={t('model_score_hint')} className="text-sm tabular-nums text-muted">
                  {s.score.toFixed(2)}
                </span>
              </label>
            </li>)
        })}
        {added.map((label) => (
          <li key={label} className="flex min-h-11 items-center gap-3 rounded-lg bg-accent-soft px-3">
            <span className="min-w-0 flex-1 font-medium">{label}</span>
            <button type="button" aria-label={`${t('undo')} ${label}`} disabled={disabled}
                    onClick={() => onRemoveAdded(label)}
                    className="grid size-11 place-items-center rounded-md text-muted hover:text-ink">
              <X aria-hidden className="size-4" />
            </button>
          </li>))}
      </ul>
      <button type="button" onClick={onAdd} disabled={disabled}
              className="flex min-h-11 items-center gap-2 rounded-lg px-3 text-accent hover:bg-accent-soft disabled:opacity-50">
        <Plus aria-hidden className="size-4" />
        {t('add_species')}
        <kbd className="ml-auto text-sm text-muted">/</kbd>
      </button>
    </div>)
}
