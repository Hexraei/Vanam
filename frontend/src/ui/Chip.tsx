import type { ReactNode } from 'react'

type Tone = 'neutral' | 'protect' | 'attn' | 'accent'

const tones: Record<Tone, string> = {
  neutral: 'bg-bg text-muted border-line',
  protect: 'bg-protect text-white border-protect',
  attn: 'bg-attn-bg text-attn border-attn/30',
  accent: 'bg-accent-soft text-accent border-accent/30',
}

export function Chip({ tone = 'neutral', icon, children }:
  { tone?: Tone, icon?: ReactNode, children: ReactNode }) {
  return (
    <span className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-sm ${tones[tone]}`}>
      {icon}{children}
    </span>)
}
