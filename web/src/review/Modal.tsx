import { useEffect, useRef, type KeyboardEvent, type ReactNode } from 'react'
import { createPortal } from 'react-dom'

/**
 * A modal dialog. Focus goes to its first button, stays inside, and returns when it closes. A press
 * beside the box closes it.
 */
export function Modal({ label, className, onClose, children }:
  { label: string; className: string; onClose(): void; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const before = document.activeElement
    box.current?.querySelector('button')?.focus()
    return () => { if (before instanceof HTMLElement) before.focus() }
  }, [])
  function onKeyDown(e: KeyboardEvent) {
    if (e.key === 'Escape') {
      e.preventDefault()
      onClose()
    } else if (e.key === 'Tab') {
      const all = [...box.current?.querySelectorAll<HTMLElement>('button, a[href]') ?? []]
      const at = all.indexOf(document.activeElement as HTMLElement)
      e.preventDefault()
      all[(at + (e.shiftKey ? -1 : 1) + all.length) % all.length]?.focus()
    }
  }
  return createPortal(
    <div className="modal" onKeyDown={onKeyDown} onMouseDown={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <div ref={box} className={className} role="dialog" aria-modal="true" aria-label={label}>{children}</div>
    </div>, document.body)
}
