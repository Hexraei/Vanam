import type { ReactNode } from 'react'

type Tone = 'neutral' | 'protect' | 'attn' | 'accent'

const tones: Record<Tone, string> = {
  neutral: 'bg-surface-2 text-ink-soft border-line',
  protect: 'bg-protect text-white border-protect',
  attn: 'bg-attn-bg text-attn border-attn/25',
  accent: 'bg-accent-soft text-accent-strong border-accent/25',
}

export function Chip({ tone = 'neutral', icon, children, className = '' }:
  { tone?: Tone, icon?: ReactNode, children: ReactNode, className?: string }) {
  return (
    <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-[0.8125rem] font-medium leading-5 ${tones[tone]} ${className}`}>
      {icon}{children}
    </span>)
}
