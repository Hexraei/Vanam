import { useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { useNavigate } from 'react-router'
import { api } from '../api/client'
import type { EventDetail } from '../api/types'
import { offerUndo } from './undoStore'

type Mode = 'review' | 'second_review'

const eventUrl = (id: number, mode: Mode) =>
  `/api/events/${id}${mode === 'review' ? '' : `?mode=${mode}`}`
const pageUrl = (id: number | null, mode: Mode) =>
  id === null ? '/review' : `/review/${id}${mode === 'review' ? '' : `?mode=${mode}`}`

/** Preloads the next event (data and first image) while this one is open, and returns
 * `advance`, which moves on after a save and offers Undo for review decisions. */
export function useAdvance(event: EventDetail | undefined, mode: Mode) {
  const client = useQueryClient()
  const navigate = useNavigate()
  const next = event?.next_event_id ?? null

  useEffect(() => {
    if (next === null) return
    let cancelled = false
    void client.prefetchQuery({
      queryKey: ['event', next, mode],
      queryFn: () => api.get<EventDetail>(eventUrl(next, mode)),
    }).then(() => {
      const first = client.getQueryData<EventDetail>(['event', next, mode])?.frames[0]
      if (!cancelled && first) new Image().src = `/api/frames/${first.id}`
    })
    return () => { cancelled = true }
  }, [client, next, mode])

  return (savedEventId: number, nextEventId: number | null, undoable: boolean) => {
    void client.invalidateQueries({ queryKey: ['queue'] })
    void client.invalidateQueries({ queryKey: ['status'] })
    void client.invalidateQueries({ queryKey: ['event', savedEventId] })
    if (undoable) offerUndo({ eventId: savedEventId })
    navigate(pageUrl(nextEventId, mode))
  }
}
