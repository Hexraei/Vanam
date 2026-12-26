import type { ImportSummary } from '../api/types'
import { formatNumber } from '../home/format'
import { t, type CopyKey } from '../i18n'

const ROWS: ReadonlyArray<readonly [keyof ImportSummary, CopyKey]> = [
  ['copied', 'import.state_copied_verified'], ['already_had', 'import.state_duplicate'],
  ['problems', 'import.count_problems'], ['not_processed', 'import.state_not_analysed'],
  ['not_media', 'import.count_not_media'], ['new_events', 'import.count_new_events'],
]

/** What happened to the files, from the server's summary; zero rows are left out. */
export function Counts({ summary }: { summary: ImportSummary }) {
  const rows = ROWS.map(([key, label]) => [label, Number(summary[key] ?? 0)] as const).filter(([, n]) => n > 0)
  if (rows.length === 0) return null
  return (
    <section className="import-card" aria-labelledby="import-counts-title">
      <h2 className="import-card__title" id="import-counts-title">{t('import.counts_title')}</h2>
      <ul className="import-counts">
        {rows.map(([label, n]) => <li key={label}>{t(label)}: {formatNumber(n)}</li>)}
      </ul>
    </section>
  )
}
