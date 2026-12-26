import { useEffect, useEffectEvent } from 'react'

const TEXT_INPUT = 'textarea, select, input:not([type="checkbox"]):not([type="radio"]), [contenteditable="true"]'
const PRESSABLE = 'button, a, summary, [role="button"]'

/**
 * The key of a page shortcut (single letters in lower case, "ctrl+z" for the usual undo), or null
 * when the key belongs to something else: a text field, a focused control, an open dialog or the browser.
 */
export function shortcutOf(e: KeyboardEvent): string | null {
  if (e.defaultPrevented || document.querySelector('[role="dialog"]')) return null
  const target = e.target instanceof Element ? e.target : null
  if (target?.closest(TEXT_INPUT)) return null
  const key = e.key.length === 1 ? e.key.toLowerCase() : e.key
  if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && key === 'z') return e.repeat ? null : 'ctrl+z'
  if (e.ctrlKey || e.metaKey || e.altKey) return null
  if (e.repeat && !key.startsWith('Arrow')) return null // a held key acts once
  if ((key === 'Enter' || key === ' ') && target?.closest(PRESSABLE)
    && !target.closest('[data-shortcuts="all"]')) return null
  return key
}

/**
 * Page shortcuts; `run` returns true when it used the key. Listens in the capture phase, so that an
 * open menu is still there to be seen when Escape is meant for it.
 */
export function useShortcuts(run: (key: string) => boolean): void {
  const onKey = useEffectEvent((e: KeyboardEvent) => {
    const key = shortcutOf(e)
    if (key !== null && run(key)) e.preventDefault()
  })
  useEffect(() => {
    const listener = (e: KeyboardEvent) => onKey(e)
    window.addEventListener('keydown', listener, true)
    return () => window.removeEventListener('keydown', listener, true)
  }, [])
}
