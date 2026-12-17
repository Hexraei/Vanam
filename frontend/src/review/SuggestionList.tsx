import { Check, Plus, X } from 'lucide-react'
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
    <div className="flex flex-col gap-2">
      <ul className="flex flex-col gap-2">
        {suggestions.map((s, i) => {
          const isWrong = wrong.has(s.id)
          const isTicked = ticked.has(s.id) && !isWrong
          const pct = Math.max(0, Math.min(1, s.score)) * 100
          return (
            <li key={s.id}>
              <label onMouseEnter={() => onFocus(i)}
                     className={`relative flex min-h-14 cursor-pointer items-center gap-3 overflow-hidden rounded-2xl border px-3.5 py-2.5 transition-colors duration-100 has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-accent has-[:focus-visible]:ring-offset-2 has-[:focus-visible]:ring-offset-bg ${
                       isTicked ? 'border-accent bg-accent-soft'
                         : i === focused ? 'border-ink/35 bg-surface' : 'border-line bg-surface'} ${
                       isWrong ? 'cursor-not-allowed border-dashed opacity-60' : 'hover:border-ink/35'}`}>
                <span aria-hidden className={`grid size-7 shrink-0 place-items-center rounded-full font-mono text-xs font-semibold ${
                  isTicked ? 'bg-accent text-white' : 'bg-surface-2 text-ink-soft ring-1 ring-line-strong'}`}>
                  {isTicked ? <Check className="size-4" /> : i + 1}
                </span>
                <input type="checkbox" className="sr-only" checked={isTicked}
                       disabled={disabled || isWrong} onChange={() => onToggle(s.id)}
                       onFocus={() => onFocus(i)} />
                <span className={`min-w-0 flex-1 leading-snug ${isWrong ? 'line-through decoration-protect/70' : ''} ${isTicked ? 'font-semibold' : 'font-medium'}`}>
                  <LabelName label={s.label} />
                </span>
                <span title={t('model_score_hint')} className="shrink-0 cursor-help font-mono text-xs text-muted">
                  {s.score.toFixed(2)}
                </span>
                <span aria-hidden className="absolute inset-x-0 bottom-0 h-0.5 bg-line/70">
                  <span className={`block h-full ${isTicked ? 'bg-accent' : 'bg-ink/25'}`} style={{ width: `${pct}%` }} />
                </span>
              </label>
            </li>)
        })}
        {added.map((label) => (
          <li key={label} className="flex min-h-14 items-center gap-3 rounded-2xl border border-accent bg-accent-soft pl-3.5">
            <span aria-hidden className="grid size-7 shrink-0 place-items-center rounded-full bg-accent text-white">
              <Plus className="size-4" />
            </span>
            <span className="min-w-0 flex-1 font-semibold text-accent-strong">{label}</span>
            <button type="button" aria-label={`${t('undo')} ${label}`} disabled={disabled}
                    onClick={() => onRemoveAdded(label)}
                    className="grid size-11 place-items-center rounded-full text-muted transition-colors duration-100 hover:text-ink">
              <X aria-hidden className="size-4" />
            </button>
          </li>))}
      </ul>
      <button type="button" onClick={onAdd} disabled={disabled}
              className="flex min-h-12 items-center gap-2.5 rounded-2xl border border-dashed border-line-strong px-3.5 font-semibold text-accent transition-colors duration-100 hover:border-accent hover:bg-accent-tint disabled:opacity-50">
        <Plus aria-hidden className="size-4" />
        {t('add_species')}
        <Kbd className="ml-auto">/</Kbd>
      </button>
    </div>)
}
