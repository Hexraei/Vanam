import type { HTMLAttributes, ReactNode } from 'react'

/** White panel with a hairline border; the base block for forms, lists and summaries. */
export function Card({ className = '', ...rest }: HTMLAttributes<HTMLDivElement>) {
  return <div className={`rounded-xl border border-line bg-surface shadow-card ${className}`} {...rest} />
}

/** Page title row: a title, an optional line under it, and actions on the right. */
export function PageHeader({ title, sub, actions }:
  { title: ReactNode, sub?: ReactNode, actions?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end gap-x-4 gap-y-3">
      <div className="min-w-0 flex-1">
        <h1 className="text-2xl font-semibold tracking-tight text-ink">{title}</h1>
        {sub && <p className="mt-1 text-muted">{sub}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>)
}

/** A calm empty or finished state: one icon, one line, an optional action. */
export function EmptyState({ icon, title, body, action }:
  { icon: ReactNode, title: ReactNode, body?: ReactNode, action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-3 px-6 py-14 text-center">
      <div aria-hidden className="grid size-14 place-items-center rounded-full bg-accent-soft text-accent">{icon}</div>
      <p className="text-lg font-semibold text-ink">{title}</p>
      {body && <p className="max-w-sm text-muted">{body}</p>}
      {action}
    </div>)
}

/** Grey placeholder rows shown while a list loads, so the page keeps its shape. */
export function SkeletonRows({ n = 4, className = 'h-20' }: { n?: number, className?: string }) {
  return (
    <div aria-hidden className="flex flex-col gap-2">
      {Array.from({ length: n }, (_, i) => <div key={i} className={`skeleton ${className}`} />)}
    </div>)
}
