/** Single-key review commands. Keys typed into a text field are never commands. */
export type Command =
  | { type: 'tick', n: number }
  | { type: 'confirm' | 'wrong' | 'empty' | 'skip' | 'undo' | 'prev' | 'next' | 'boxes'
      | 'picker' | 'back' }

function isTextTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false
  const tag = target.tagName
  return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT'
    || target.isContentEditable || target.getAttribute('contenteditable') === 'true'
}

const SINGLE: Record<string, Command['type']> = {
  Enter: 'confirm', r: 'wrong', e: 'empty', s: 'skip', u: 'undo', ArrowLeft: 'prev',
  ArrowRight: 'next', b: 'boxes', '/': 'picker', Escape: 'back',
}

export function commandFor(e: KeyboardEvent): Command | null {
  if (isTextTarget(e.target)) return null
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') return { type: 'undo' }
  if (e.ctrlKey || e.metaKey || e.altKey) return null
  if (/^[1-9]$/.test(e.key)) return { type: 'tick', n: Number(e.key) }
  const key = e.key.length === 1 ? e.key.toLowerCase() : e.key
  const type = SINGLE[key]
  return type ? { type } as Command : null
}
