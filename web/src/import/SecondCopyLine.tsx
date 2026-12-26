import type { SecondCopy } from '../api/types'
import { formatNumber } from '../home/format'
import { t } from '../i18n'
import { describeSecondCopyReason } from './data'

/** Null or undefined means the server does not say: then neither "yes" nor "no" is claimed. */
export function secondCopyText(c: SecondCopy | null | undefined): string {
  if (!c) return t('import.second_unknown')
  return c.verified > 0
    ? t('import.second_verified', { verified: formatNumber(c.verified), total: formatNumber(c.total) })
    : t('import.no_second_copy')
}

/** The second-copy count, and a plain reason when one was asked for but not made. */
export function SecondCopyLine({ copy }: { copy: SecondCopy | null | undefined }) {
  const reason = copy && (copy.verified < copy.total || copy.verified === 0)
    ? describeSecondCopyReason(copy.skipped_reason) : null
  return (
    <>
      <p className="t-label">{secondCopyText(copy)}</p>
      {reason && <p className="t-small">{t(reason)}</p>}
    </>
  )
}
