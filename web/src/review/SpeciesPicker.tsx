import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import { t } from '../i18n'
import { labelName } from './data'
import type { Added } from './decision'
import { LabelText } from './Suggestions'

const DEBOUNCE_MS = 120
const LIMIT = 8

/**
 * Search for a species by English or scientific name; a name the list does not have can be used as
 * typed. `what` answers "What is it?" after "not this", the only place where "Can't tell" fits.
 */
export function SpeciesPicker({ what, onPick, onCantTell, onClose }:
  { what: boolean; onPick(a: Added): void; onCantTell(): void; onClose(): void }) {
  const id = useId()
  const box = useRef<HTMLElement>(null)
  const [text, setText] = useState('')
  const [q, setQ] = useState('')
  const [active, setActive] = useState(0)
  const [count, setCount] = useState('')
  const typed = text.trim()

  useEffect(() => { box.current?.scrollIntoView?.({ block: 'nearest' }) }, [])
  useEffect(() => {
    const timer = setTimeout(() => setQ(typed), DEBOUNCE_MS)
    return () => clearTimeout(timer)
  }, [typed])

  const search = useQuery({
    queryKey: ['species', q],
    queryFn: () => api.get('/api/species', { query: { q, limit: LIMIT } }),
    enabled: q !== '',
    staleTime: 60_000,
    placeholderData: keepPreviousData,
  })
  // Results of an older text must not be picked by a quick Enter.
  const settled = typed !== '' && typed === q && !search.isPlaceholderData && !search.isFetching
  const found = settled ? search.data ?? [] : []
  const same = found.some((l) => [l.key, l.common, l.scientific, l.raw]
    .some((n) => n?.toLowerCase() === typed.toLowerCase()))
  const options: Added[] = found.map((l) => ({ key: l.key, name: labelName(l) }))
  if (settled && !same) options.push({ key: typed, name: typed })
  const current = Math.min(active, options.length - 1)

  function pick(o: Added | undefined) {
    if (!o) return
    const n = Number(count)
    onPick(count !== '' && Number.isInteger(n) && n >= 1 ? { ...o, count: n } : o)
  }
  function onKeyDown(e: KeyboardEvent) {
    if (e.key === 'Escape') onClose()
    else if (e.key === 'Enter') pick(options[current])
    else if (e.key === 'ArrowDown') setActive(Math.min(options.length - 1, current + 1))
    else if (e.key === 'ArrowUp') setActive(Math.max(0, current - 1))
    else return
    e.preventDefault()
  }
  return (
    <section className="picker" ref={box} aria-labelledby={`${id}-title`}>
      <h2 className="review-section" id={`${id}-title`}>{t(what ? 'review.picker_what' : 'review.picker_change')}</h2>
      <p className="review-muted t-body">{t(what ? 'review.picker_what_hint' : 'review.picker_change_hint')}</p>
      <label className="t-small" htmlFor={`${id}-q`}>{t('review.picker_search')}</label>
      <input id={`${id}-q`} className="review-input" type="text" role="combobox" autoFocus autoComplete="off"
        maxLength={120} value={text} aria-expanded={options.length > 0} aria-controls={`${id}-list`}
        aria-autocomplete="list" aria-activedescendant={options.length > 0 ? `${id}-${current}` : undefined}
        onChange={(e) => { setText(e.target.value); setActive(0) }} onKeyDown={onKeyDown} />
      <p className="t-small review-muted" role="status">
        {typed !== '' && search.isError ? t('review.picker_error')
          : typed !== '' && !settled ? t('review.picker_searching')
            : settled && found.length === 0 ? t('review.picker_none') : ''}
      </p>
      <ul className="picker__list" role="listbox" id={`${id}-list`} aria-label={t('review.picker_search')}
        hidden={options.length === 0}>
        {options.map((o, i) => (
          <li key={i < found.length ? o.key : 'typed'} id={`${id}-${i}`} role="option" aria-selected={i === current}
            className="picker__option label" onMouseDown={(e) => e.preventDefault()} onClick={() => pick(o)}>
            {i < found.length ? <LabelText label={found[i]} /> : t('review.picker_typed', { name: o.name })}
          </li>
        ))}
      </ul>
      <label className="t-small" htmlFor={`${id}-n`}>{t('review.picker_count')}</label>
      <input id={`${id}-n`} className="review-input review-input--short" type="number" min={1} inputMode="numeric"
        value={count} onChange={(e) => setCount(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Escape' || e.key === 'Enter') onKeyDown(e) }} />
      <div className="picker__actions">
        {what && (
          <button type="button" className="btn btn-secondary" onClick={onCantTell}>{t('review.picker_cant_tell')}</button>
        )}
        <button type="button" className="review-link" onClick={onClose}>{t('review.picker_close')}</button>
      </div>
    </section>
  )
}
