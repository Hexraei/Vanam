import type { ReactNode } from 'react'

/** Bottom-centre status toast, clear of the decision bar; announced politely to screen readers. */
export function Toast({ children }: { children: ReactNode }) {
  return (
    <div role="status" aria-live="polite"
         className="fixed bottom-24 left-1/2 z-50 flex max-w-[calc(100vw-2rem)] -translate-x-1/2 items-center gap-3 rounded-xl bg-ink py-1.5 pl-4 pr-1.5 text-white shadow-pop">
      {children}
    </div>)
}
