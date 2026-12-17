import { FlaskConical } from 'lucide-react'
import { useT } from '../i18n/useT'

/** Spec 7.1: shown on every page while any mock model run exists; never dismissible. */
export function MockStrip() {
  const t = useT()
  return (
    <div data-testid="mock-strip" role="note"
         className="flex items-center justify-center gap-2 bg-protect px-4 py-1.5 text-center font-mono text-xs font-semibold uppercase tracking-wide text-white">
      <FlaskConical aria-hidden className="size-3.5 shrink-0" />
      <span>{t('mock_banner')}</span>
    </div>)
}
