import type { ReactNode } from 'react'

type Tone = 'neutral' | 'protect' | 'attn' | 'accent' | 'dark'

const tones: Record<Tone, string> = {
  neutral: 'bg-surface-2 text-ink-soft ring-line-strong',
  protect: 'bg-protect text-white ring-protect',
  attn: 'bg-attn-bg text-attn ring-attn/30',
  accent: 'bg-accent-soft text-accent-strong ring-accent/30',
  dark: 'bg-white/8 text-white ring-white/20',
}

/** A small square-cornered tag, set in the mono face so it reads as a field note. */
export function Chip({ tone = 'neutral', icon, children, className = '' }:
  { tone?: Tone, icon?: ReactNode, children: ReactNode, className?: string }) {
  return (
    <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded-md px-2 py-0.5 font-mono text-[0.75rem] font-medium uppercase leading-5 tracking-wide ring-1 ring-inset ${tones[tone]} ${className}`}>
      {icon}{children}
    </span>)
}
