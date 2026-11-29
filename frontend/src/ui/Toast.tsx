import type { ReactNode } from 'react'

/** Bottom-centre status toast; announced politely to screen readers. */
export function Toast({ children }: { children: ReactNode }) {
  return (
    <div role="status" aria-live="polite"
         className="fixed bottom-24 left-1/2 z-50 flex -translate-x-1/2 items-center gap-3 rounded-lg bg-ink px-4 py-2 text-white shadow-lg">
      {children}
    </div>)
}
