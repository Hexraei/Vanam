import { useQuery } from '@tanstack/react-query'
import { Search } from 'lucide-react'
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

  const search = useQuery({
    queryKey: ['species', q],
    queryFn: () => api.get<LabelView[]>(`/api/species?q=${encodeURIComponent(q)}&limit=8`),
    enabled: q.length > 0,
    staleTime: 60_000,
  })
  const results = search.data ?? []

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
    <div ref={box} className="flex flex-col gap-2 rounded-2xl border-2 border-ink bg-surface p-2.5">
      {mode === 'what_is_it' && (
        <p className="px-1 pt-0.5 font-display text-lg font-semibold text-ink">{title}</p>)}
      <div className="flex gap-2">
        <div className="relative min-w-0 flex-1">
          <Search aria-hidden className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" />
          <input role="combobox" aria-label={title} placeholder={t('species_search_placeholder')} autoFocus value={text}
                 aria-expanded={results.length > 0} aria-controls={listId} aria-autocomplete="list"
                 aria-activedescendant={results.length > 0 ? optionId(active) : undefined}
                 onChange={(e) => setText(e.target.value)} onKeyDown={onKeyDown}
                 className="min-h-12 w-full rounded-xl border border-line-strong bg-surface-2 pl-9 pr-3 outline-none focus:border-accent focus:bg-surface focus:ring-4 focus:ring-accent/15" />
        </div>
        <input type="number" min={1} inputMode="numeric" aria-label={t('count')} placeholder="#"
               title={t('count')}
               value={count} onChange={(e) => setCount(e.target.value)}
               onKeyDown={(e) => { if (e.key === 'Escape') onClose() }}
               className="min-h-12 w-16 rounded-xl border border-line-strong bg-surface-2 px-2 text-center font-mono outline-none focus:border-accent focus:bg-surface focus:ring-4 focus:ring-accent/15" />
      </div>
      {results.length > 0 && (
        <ul role="listbox" id={listId} aria-label={title} className="flex flex-col gap-0.5">
          {results.map((r, i) => (
            <li key={r.key} id={optionId(i)} role="option" aria-selected={i === active}
                onMouseEnter={() => setActive(i)} onMouseDown={(e) => e.preventDefault()}
                onClick={() => pick(r)}
                className={`flex min-h-11 cursor-pointer items-center rounded-xl px-3 py-1.5 ${i === active ? 'bg-accent-soft' : ''}`}>
              <LabelName label={r} />
            </li>))}
        </ul>)}
      {q.length > 0 && search.isSuccess && !search.isFetching && results.length === 0 && (
        <p className="px-3 py-1 text-sm text-muted">{t('species_none')}</p>)}
      <div className="flex flex-wrap items-center gap-2 border-t border-line px-1 pt-2">
        {mode === 'what_is_it' && (
          <button type="button" onClick={onCantTell}
                  className="min-h-11 rounded-full px-4 font-semibold text-ink-soft ring-1 ring-line-strong hover:bg-surface-2 hover:text-ink">
            {t('cant_tell')}
          </button>)}
        <span className="ml-auto hidden font-mono text-[0.6875rem] text-muted sm:inline">{t('picker_keys')}</span>
      </div>
    </div>)
}
