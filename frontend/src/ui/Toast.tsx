import type { ReactNode } from 'react'

/** Bottom status toast, clear of the decision buttons; announced politely to screen readers. */
export function Toast({ children }: { children: ReactNode }) {
  return (
    <div role="status" aria-live="polite"
         className="fixed bottom-6 left-1/2 z-50 flex max-w-[calc(100vw-2rem)] -translate-x-1/2 items-center gap-3 rounded-full border border-stage-line bg-stage py-1.5 pl-5 pr-1.5 text-white shadow-[0_18px_40px_-12px_rgb(0_0_0/0.45)]">
      {children}
    </div>)
}
