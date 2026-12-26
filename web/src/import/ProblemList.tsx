import { t } from '../i18n'
import { formatNumber } from '../home/format'
import { describeProblem, stateLabel, type ImportStatus } from './data'

export const PROBLEM_CAP = 200

/** Scrollable list of problem files (at most 200 rows) with an "and N more" line. */
export function ProblemList({ status }: { status: ImportStatus }) {
  const shown = status.problems.slice(0, PROBLEM_CAP)
  const more = Math.max(0, status.problems_total - shown.length)
  if (shown.length === 0 && more === 0) return null
  const hasLink = shown.some((p) => p.state === 'skipped_type')
  return (
    <section className="import-card" aria-labelledby="import-problems-title">
      <h2 className="import-card__title" id="import-problems-title">{t('import.problems_title')}</h2>
      {/* Focusable so keyboard users can scroll the list. */}
      <ul className="import-problems" tabIndex={0} aria-labelledby="import-problems-title">
        {shown.map((p) => (
          <li className="import-problem" key={`${p.relpath}:${p.state}`}>
            <p className="import-problem__file"><bdi>{p.relpath}</bdi></p>
            <p className="import-problem__state">{t(stateLabel(p.state))}</p>
            <p className="import-problem__why">{t(describeProblem(p.code, p.state))}</p>
          </li>
        ))}
      </ul>
      {more > 0 && <p className="t-small">{t('import.problems_more', { n: formatNumber(more) })}</p>}
      {hasLink && <p className="t-small">{t('import.link_note')}</p>}
    </section>
  )
}
