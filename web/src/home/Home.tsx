import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSessionRefresh } from '../auth/SessionProvider'
import { t } from '../i18n'
import { CameraMap } from './CameraMap'
import { HOME_STALE_MS, homeKey, loadHome } from './data'
import { LatestPhotos } from './LatestPhotos'
import { Overview } from './Overview'
import { Welcome } from './Welcome'
import { WeekCounts } from './WeekCounts'
import './home.css'

function Loading() {
  return (
    <div className="home__row" role="status" aria-live="polite">
      <span className="sr-only">{t('home.loading')}</span>
      <div className="card skeleton skeleton--tall" aria-hidden="true" />
      <div className="card skeleton skeleton--tall" aria-hidden="true" />
    </div>
  )
}

export function Home() {
  const qc = useQueryClient()
  // The week whose data is on screen: null is the default view. A new week is committed
  // only after its request succeeds, so a failed request keeps the previous week.
  const [week, setWeek] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [weekError, setWeekError] = useState(false)
  const q = useQuery({
    queryKey: homeKey(week), queryFn: () => loadHome(week), staleTime: HOME_STALE_MS,
  })

  useSessionRefresh(q.dataUpdatedAt, week)

  async function goTo(target: string) {
    setBusy(true)
    setWeekError(false)
    try {
      await qc.fetchQuery({
        queryKey: homeKey(target), queryFn: () => loadHome(target), staleTime: HOME_STALE_MS, retry: false,
      })
      setWeek(target)
    } catch {
      setWeekError(true)
    } finally {
      setBusy(false)
    }
  }

  const data = q.data
  return (
    <div className="home">
      <Welcome />
      {data ? (
        <>
          <div className="home__row">
            <Overview data={data} />
            <WeekCounts week={data.week} busy={busy} error={weekError} onGo={(w) => void goTo(w)} />
          </div>
          <div className="home__row">
            <CameraMap cameras={data.cameras} />
            <LatestPhotos photos={data.latest_photos} />
          </div>
        </>
      ) : q.isError ? (
        <div className="card state" role="alert">
          <p className="state__text">{t('home.error')}</p>
          <button type="button" className="btn btn-primary" onClick={() => void q.refetch()}>
            {t('home.retry')}
          </button>
        </div>
      ) : (
        <>
          <Loading />
          <Loading />
        </>
      )}
    </div>
  )
}
