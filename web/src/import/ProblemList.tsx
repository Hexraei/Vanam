import type { ImportJob } from '../api/types'
import { t } from '../i18n'
import { formatNumber } from '../home/format'
import { describeProblem, problemsTotal, stateLabel } from './data'

export const PROBLEM_CAP = 200

/** Scrollable list of problem files (at most 200 rows) with an "and N more" line. */
export function ProblemList({ job }: { job: ImportJob }) {
  const shown = job.problems.slice(0, PROBLEM_CAP)
  const more = Math.max(0, problemsTotal(job) - shown.length)
  if (shown.length === 0 && more === 0) return null
  return (
    <section className="import-card" aria-labelledby="import-problems-title">
      <h2 className="import-card__title" id="import-problems-title">{t('import.problems_title')}</h2>
      {shown.length > 0 && (
        // Focusable so keyboard users can scroll the list.
        <ul className="import-problems" tabIndex={0} aria-labelledby="import-problems-title">
          {shown.map((p) => (
            <li className="import-problem" key={`${p.file}:${p.state}`}>
              <p className="import-problem__file"><bdi>{p.file}</bdi></p>
              <p className="import-problem__state">{t(stateLabel(p.state))}</p>
              <p className="import-problem__why">{t(describeProblem(p.state, p.error))}</p>
            </li>
          ))}
        </ul>
      )}
      {more > 0 && (
        <p className="t-small">
          {t(shown.length > 0 ? 'import.problems_more' : 'import.problems_only_count', { n: formatNumber(more) })}
        </p>
      )}
    </section>
  )
}
