import { useT } from '../i18n/useT'

/** Spec 7.1: shown on every page while any mock model run exists; never dismissible. */
export function MockStrip() {
  const t = useT()
  return (
    <div data-testid="mock-strip" role="note"
         className="bg-protect px-4 py-1.5 text-center text-sm font-semibold text-white">
      {t('mock_banner')}
    </div>)
}
