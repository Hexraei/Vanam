import type { ButtonHTMLAttributes } from 'react'

type Variant = 'primary' | 'secondary' | 'quiet'

const styles: Record<Variant, string> = {
  primary: 'bg-accent text-white hover:brightness-110 disabled:opacity-50',
  secondary: 'bg-surface text-ink border border-line hover:bg-accent-soft disabled:opacity-50',
  quiet: 'text-muted hover:text-ink hover:bg-accent-soft disabled:opacity-50',
}

export function Button({ variant = 'secondary', className = '', ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return <button className={`inline-flex min-h-11 items-center justify-center gap-2 rounded-lg px-4 font-medium ${styles[variant]} ${className}`} {...rest} />
}
