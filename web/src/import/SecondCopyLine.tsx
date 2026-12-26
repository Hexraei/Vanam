import { t } from '../i18n'
import { describeSecondCopyReason, type SecondCopy } from './data'
import { secondCopyText } from './History'

/** The second-copy count, and a plain reason when one was asked for but not made. */
export function SecondCopyLine({ copy }: { copy: SecondCopy }) {
  const reason = copy.verified < copy.total || copy.verified === 0 ? describeSecondCopyReason(copy.skipped_reason) : null
  return (
    <>
      <p className="t-label">{secondCopyText(copy)}</p>
      {reason && <p className="t-small">{t(reason)}</p>}
    </>
  )
}
