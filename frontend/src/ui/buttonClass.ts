/** Shared button look, for buttons and for links styled as buttons. Pill shaped. `sun` is the
 * primary action on the dark photo screens. */
export type Variant = 'primary' | 'secondary' | 'quiet' | 'danger' | 'sun' | 'ghostDark'
export type Size = 'md' | 'lg'

const styles: Record<Variant, string> = {
  primary: 'bg-accent text-white hover:bg-accent-strong active:bg-accent-strong',
  secondary: 'border border-line-strong bg-surface text-ink hover:border-ink/40 hover:bg-surface-2',
  quiet: 'text-ink-soft hover:bg-ink/5 hover:text-ink',
  danger: 'border border-protect/35 bg-surface text-protect hover:bg-protect-soft',
  sun: 'bg-sun text-ink hover:bg-sun-strong active:bg-sun-strong',
  ghostDark: 'border border-stage-line text-white hover:bg-white/10',
}
const sizes: Record<Size, string> = {
  md: 'min-h-11 px-5',
  lg: 'min-h-13 px-6 text-[1.0625rem]',
}

/** Every size keeps the 44 px touch target from the spec. */
export const buttonClass = (variant: Variant = 'secondary', size: Size = 'md') =>
  'inline-flex items-center justify-center gap-2 rounded-full font-semibold transition-colors duration-100 '
  + 'disabled:cursor-not-allowed disabled:opacity-40 '
  + `${sizes[size]} ${styles[variant]}`
