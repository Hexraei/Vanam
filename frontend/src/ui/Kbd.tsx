import type { ReactNode } from 'react'

/** A keyboard hint. Hidden on touch-only layouts, where there is no keyboard to press. */
export function Kbd({ children, tone = 'light', className = '' }:
  { children: ReactNode, tone?: 'light' | 'dark' | 'onAccent', className?: string }) {
  const look = tone === 'dark' ? 'border-white/25 bg-white/10 text-white/80'
    : tone === 'onAccent' ? 'border-white/30 bg-white/15 text-white/90'
      : 'border-line-strong bg-surface-2 text-muted'
  return (
    <kbd className={`hidden min-w-6 items-center justify-center rounded-md border border-b-2 px-1.5 text-xs font-medium leading-5 sm:inline-flex ${look} ${className}`}>
      {children}
    </kbd>)
}
