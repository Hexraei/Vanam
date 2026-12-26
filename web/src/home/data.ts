import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import type { CameraPoint, HomeOut } from '../api/types'

export type { CameraPoint, HomeOut, LatestPhoto, SpeciesRow } from '../api/types'
export type Band = CameraPoint['band']

/** `null` is the default view (the week of the most recent day with photos). */
export const homeKey = (week: string | null) => ['home', week] as const
export const HOME_STALE_MS = 30_000

export const loadHome = (week: string | null): Promise<HomeOut> =>
  api.get('/api/home', week === null ? {} : { query: { week } })

/**
 * Camera counts for the toolbar. Reads the default Home query from the cache and never
 * fetches (enabled: false), so pages other than Home make no /api/home request.
 */
export function useHomeCameraCounts() {
  const { data } = useQuery({
    queryKey: homeKey(null), queryFn: () => loadHome(null),
    enabled: false, staleTime: Infinity, select: (d) => d.totals,
  })
  return data ? { withPhotos: data.cameras_with_photos, total: data.cameras_registered } : null
}

/** Every registered camera, for the import form. Shares the default Home query. */
export function useCameras() {
  return useQuery({
    queryKey: homeKey(null), queryFn: () => loadHome(null), staleTime: HOME_STALE_MS,
    select: (d) => d.cameras,
  })
}
