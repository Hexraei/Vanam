import { t } from '../i18n'
import { formatStamp, isTrueTime } from './format'

/** A time with its quality: estimated or missing times are labelled, never shown as true. */
export function Time({ value, quality }: { value: string | null | undefined; quality: string | null | undefined }) {
  const text = formatStamp(value)
  if (text === null) {
    return (
      <span className="time">
        <span aria-hidden="true">{'\u2013'}</span>
        <span className="time__note">{t('home.time_unknown')}</span>
      </span>
    )
  }
  return (
    <span className="time">
      <span>{text}</span>
      {!isTrueTime(quality) && <span className="time__note">{t('home.time_fallback')}</span>}
    </span>
  )
}
