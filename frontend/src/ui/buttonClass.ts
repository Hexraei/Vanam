/** Shared button look, for buttons and for links styled as buttons. */
export type Variant = 'primary' | 'secondary' | 'quiet' | 'danger'
export type Size = 'md' | 'lg'

const styles: Record<Variant, string> = {
  primary: 'bg-accent text-white shadow-card hover:bg-accent-strong active:bg-accent-strong',
  secondary: 'border border-line-strong bg-surface text-ink shadow-card hover:border-accent/40 hover:bg-accent-tint',
  quiet: 'text-muted hover:bg-accent-soft hover:text-ink',
  danger: 'border border-protect/30 bg-surface text-protect hover:bg-protect-soft',
}
const sizes: Record<Size, string> = {
  md: 'min-h-11 px-4',
  lg: 'min-h-12 px-5 text-[1.0625rem]',
}

/** Every size keeps the 44 px touch target from the spec. */
export const buttonClass = (variant: Variant = 'secondary', size: Size = 'md') =>
  'inline-flex items-center justify-center gap-2 rounded-lg font-medium transition-colors duration-100 '
  + 'disabled:cursor-not-allowed disabled:opacity-45 disabled:shadow-none '
  + `${sizes[size]} ${styles[variant]}`
