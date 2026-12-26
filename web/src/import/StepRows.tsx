import type { ImportJob, StepName, StepState } from '../api/types'
import { t, type CopyKey } from '../i18n'
import { stepOf } from './data'

const STEPS: ReadonlyArray<readonly [StepName, CopyKey, CopyKey]> = [
  ['copy', 'import.step_copy', 'import.step_copy_hint'],
  ['frames', 'import.step_frames', 'import.step_frames_hint'],
  ['analyse', 'import.step_analyse', 'import.step_analyse_hint'],
  ['group', 'import.step_group', 'import.step_group_hint'],
]
const STATE: Record<StepState, CopyKey> = {
  pending: 'import.step_pending', running: 'import.step_running', done: 'import.step_done',
  skipped: 'import.step_skipped', problem: 'import.step_problem', failed: 'import.step_failed',
}

/** The four steps of an import and how far each one is, exactly as the server reports them. */
export function StepRows({ job }: { job: ImportJob }) {
  return (
    <ul className="import-rows" aria-label={t('import.phases_label')}>
      {STEPS.map(([name, label, hint]) => {
        const { state } = stepOf(job, name)
        // A step left "running" by an import that ended is not running any more.
        const shown = state === 'running' && (job.state === 'failed' || job.state === 'cancelled') ? 'failed' : state
        return (
          <li key={name} className="import-row" aria-current={shown === 'running' ? 'step' : undefined}>
            <div>
              <p className="import-row__name">{t(label)}</p>
              <p className="import-row__hint">{t(hint)}</p>
            </div>
            <span className="import-row__value">{t(STATE[shown])}</span>
          </li>
        )
      })}
    </ul>
  )
}
