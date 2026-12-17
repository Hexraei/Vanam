import type { HTMLAttributes, ReactNode } from 'react'

/** A paper sheet: hairline border, no shadow. The base block for forms, lists and summaries. */
export function Card({ className = '', ...rest }: HTMLAttributes<HTMLDivElement>) {
  return <div className={`rounded-2xl border border-line bg-surface ${className}`} {...rest} />
}

/** Page title: a large display-face heading with optional actions to its right. */
export function PageHeader({ title, eyebrow, actions }:
  { title: ReactNode, eyebrow?: ReactNode, actions?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end gap-x-6 gap-y-4">
      <div className="min-w-0 flex-1">
        {eyebrow && <div className="mb-2 font-mono text-xs font-medium uppercase tracking-[0.14em] text-muted">{eyebrow}</div>}
        <h1 className="font-display text-4xl font-semibold leading-[1.05] tracking-tight text-ink sm:text-5xl">{title}</h1>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>)
}

/** A calm empty or finished state: one mark, one line, an optional action. */
export function EmptyState({ icon, title, body, action, dark = false }:
  { icon: ReactNode, title: ReactNode, body?: ReactNode, action?: ReactNode, dark?: boolean }) {
  return (
    <div className="flex flex-col items-center gap-3 px-6 py-16 text-center">
      <div aria-hidden className={`grid size-16 place-items-center rounded-full ${dark ? 'bg-white/10 text-sun' : 'bg-accent-soft text-accent'}`}>{icon}</div>
      <p className={`font-display text-2xl font-semibold ${dark ? 'text-white' : 'text-ink'}`}>{title}</p>
      {body && <p className={`max-w-sm ${dark ? 'text-stage-muted' : 'text-muted'}`}>{body}</p>}
      {action}
    </div>)
}

/** Placeholder blocks shown while a list loads, so the page keeps its shape. */
export function SkeletonGrid({ n = 6, className = 'aspect-[4/5]' }: { n?: number, className?: string }) {
  return (
    <div aria-hidden className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
      {Array.from({ length: n }, (_, i) => <div key={i} className={`skeleton ${className}`} />)}
    </div>)
}
