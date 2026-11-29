import { useQuery } from '@tanstack/react-query'
import { useEffect, useId, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'
import { api } from '../api/client'
import type { LabelView } from '../api/types'
import { useT } from '../i18n/useT'
import { LabelName } from './LabelName'

const DEBOUNCE_MS = 120

export type PickerMode = 'add' | 'what_is_it'

/** Inline species combobox: type-ahead over English and scientific names (project species
 * first), an optional count, and "Can't tell" only when answering "What is it?". */
export function SpeciesPicker({ mode, onPick, onCantTell, onClose }: {
  mode: PickerMode
  onPick: (key: string, count?: number) => void
  onCantTell: () => void
  onClose: () => void
}) {
  const t = useT()
  const listId = useId()
  const [text, setText] = useState('')
  const [q, setQ] = useState('')
  const [active, setActive] = useState(0)
  const [count, setCount] = useState('')
  const box = useRef<HTMLDivElement>(null)

  // Opened below a long suggestion list, the picker would sit under the fold.
  useEffect(() => { box.current?.scrollIntoView?.({ block: 'nearest' }) }, [])

  useEffect(() => {
    const timer = setTimeout(() => { setQ(text.trim()); setActive(0) }, DEBOUNCE_MS)
    return () => clearTimeout(timer)
  }, [text])

  const results = useQuery({
    queryKey: ['species', q],
    queryFn: () => api.get<LabelView[]>(`/api/species?q=${encodeURIComponent(q)}&limit=8`),
    enabled: q.length > 0,
    staleTime: 60_000,
  }).data ?? []

  const pick = (option: LabelView | undefined) => {
    if (!option) return
    const n = Number(count)
    onPick(option.key, Number.isInteger(n) && n >= 1 ? n : undefined)
  }
  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setActive((i) => Math.min(results.length - 1, i + 1)) }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setActive((i) => Math.max(0, i - 1)) }
    else if (e.key === 'Enter') { e.preventDefault(); pick(results[active]) }
    else if (e.key === 'Escape') { e.preventDefault(); onClose() }
  }
  const title = mode === 'what_is_it' ? t('what_is_it') : t('add_species')
  const optionId = (i: number) => `${listId}-${i}`

  return (
    <div ref={box} className="flex flex-col gap-2 rounded-lg border border-accent/40 bg-surface p-2 shadow-sm">
      <div className="flex gap-2">
        <input role="combobox" aria-label={title} placeholder={title} autoFocus value={text}
               aria-expanded={results.length > 0} aria-controls={listId} aria-autocomplete="list"
               aria-activedescendant={results.length > 0 ? optionId(active) : undefined}
               onChange={(e) => setText(e.target.value)} onKeyDown={onKeyDown}
               className="min-h-11 min-w-0 flex-1 rounded-md border border-line px-3" />
        <input type="number" min={1} inputMode="numeric" aria-label={t('count')} placeholder="#"
               value={count} onChange={(e) => setCount(e.target.value)}
               onKeyDown={(e) => { if (e.key === 'Escape') onClose() }}
               className="min-h-11 w-16 rounded-md border border-line px-2 text-center tabular-nums" />
      </div>
      {results.length > 0 && (
        <ul role="listbox" id={listId} aria-label={title} className="flex flex-col">
          {results.map((r, i) => (
            <li key={r.key} id={optionId(i)} role="option" aria-selected={i === active}
                onMouseEnter={() => setActive(i)} onMouseDown={(e) => e.preventDefault()}
                onClick={() => pick(r)}
                className={`min-h-11 cursor-pointer rounded-md px-3 py-1.5 ${i === active ? 'bg-accent-soft' : ''}`}>
              <LabelName label={r} />
            </li>))}
        </ul>)}
      {mode === 'what_is_it' && (
        <button type="button" onClick={onCantTell}
                className="min-h-11 rounded-md px-3 text-left text-muted hover:bg-accent-soft hover:text-ink">
          {t('cant_tell')}
        </button>)}
    </div>)
}
