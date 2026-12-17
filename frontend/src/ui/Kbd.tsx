import type { ReactNode } from 'react'

/** A keyboard hint. Hidden on touch-only layouts, where there is no keyboard to press. */
export function Kbd({ children, tone = 'light', className = '' }:
  { children: ReactNode, tone?: 'light' | 'dark' | 'onAccent', className?: string }) {
  const look = tone === 'dark' ? 'border-white/25 text-white/75'
    : tone === 'onAccent' ? 'border-current/35 opacity-80'
      : 'border-line-strong text-muted'
  return (
    <kbd className={`hidden min-w-6 items-center justify-center rounded border px-1 text-[0.6875rem] font-medium leading-5 sm:inline-flex ${look} ${className}`}>
      {children}
    </kbd>)
}
