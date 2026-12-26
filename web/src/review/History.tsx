import { useId } from 'react'
import type { HistoryItem } from '../api/types'
import { t, type CopyKey } from '../i18n'
import { timeText, useHistory } from './data'

const KIND: Record<Exclude<HistoryItem['kind'], 'undo' | 'second_review'>, CopyKey> = {
  accept: 'review.history_accept', correct: 'review.history_correct', reject: 'review.history_reject',
  skip: 'review.history_skip', mark_empty: 'review.history_mark_empty',
  restore_from_archive: 'review.history_restore_from_archive',
}

function Entry({ item }: { item: HistoryItem }) {
  const what = item.kind === 'undo' ? t('review.history_undo', { id: item.undoes_id ?? '' })
    : item.kind === 'second_review' ? t('review.history_second_review') : t(KIND[item.kind])
  return (
    <li className="history__item">
      <p className="history__what">{what}</p>
      <p className="t-small review-muted">{t('review.history_by', { who: item.by, when: timeText(item.at) })}</p>
      {item.kind === 'second_review' && item.agrees !== undefined && item.agrees !== null && (
        <p className="t-small">{t(item.agrees ? 'review.history_agrees' : 'review.history_differs')}</p>
      )}
      {item.labels.length > 0 && <p className="t-small">{t('review.history_species', { names: item.labels.join(', ') })}</p>}
      {item.rejected.length > 0 && <p className="t-small">{t('review.history_rejected', { names: item.rejected.join(', ') })}</p>}
      {item.note && <p className="t-small history__note">{t('review.history_note', { note: item.note })}</p>}
      {item.undone && <p className="t-small review-muted">{t('review.history_undone')}</p>}
    </li>
  )
}

/** Everything done to the event, oldest first. Left out when it cannot be read: it is extra, not the task. */
export function History({ eventId, enabled }: { eventId: number; enabled: boolean }) {
  const id = useId()
  const { data } = useHistory(eventId, enabled)
  if (!data || data.items.length === 0) return null
  return (
    <section className="history" aria-labelledby={id}>
      <h2 className="review-section" id={id}>{t('review.history_title')}</h2>
      <ol className="history__list">{data.items.map((i) => <Entry key={`${i.kind}-${i.id}`} item={i} />)}</ol>
    </section>
  )
}
