import type { Page, Route } from '@playwright/test'
import type { CameraPoint, HomeOut, Notice } from '../src/api/types'

// TODO-B: route-level mocks for the routes the server does not have yet (PendingRoute in
// src/api/types.ts). Everything else in these tests is the real server. When a route exists,
// delete its mock here and let the test meet the real one.

const cam = (id: number, name: string, over: Partial<CameraPoint>): CameraPoint => ({
  id, code: `CAM-0${id}`, name, lat: null, lon: null, band: 'none', last_photo_local: null, time_quality: null, ...over,
})
const at = '2026-12-20T18:42:00+05:30'
export const HOME: HomeOut = {
  day: '2026-12-20', events_available: true,
  totals: { events: 7, events_time_unknown: 1, species_labels: 4, cameras_with_photos: 5, cameras_registered: 5 },
  species: [
    { label: 'Asian Elephant', scientific_name: 'Elephas maximus', events: 3, last_location: 'Nullah crossing', last_seen_local: at, time_quality: 'exif' },
    { label: 'Sambar', scientific_name: 'Rusa unicolor', events: 2, last_location: 'Nullah crossing', last_seen_local: at, time_quality: 'exif' },
    { label: 'Spotted Deer', scientific_name: 'Axis axis', events: 1, last_location: 'Salt lick', last_seen_local: at, time_quality: 'exif' },
    { label: 'Indian Peafowl', scientific_name: 'Pavo cristatus', events: 1, last_location: 'Salt lick', last_seen_local: at, time_quality: 'fs_fallback' },
  ],
  week: {
    iso_week: '2026-W51', label: 'Week 51', total_events: 11,
    days: ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((weekday, i) => (
      { date: `2026-12-${14 + i}`, weekday, events: [0, 0, 0, 1, 2, 1, 7][i] })),
  },
  cameras: [
    cam(1, 'Nullah crossing', { lat: 11.5724, lon: 76.5319, band: 'day', last_photo_local: at, time_quality: 'exif' }),
    cam(2, 'Ridge trail', { lat: 11.5801, lon: 76.5402, band: 'week', last_photo_local: at, time_quality: 'exif' }),
    cam(3, 'Waterhole', { lat: 11.565, lon: 76.525, band: 'older', last_photo_local: at, time_quality: 'exif' }),
    cam(4, 'Salt lick', { lat: 11.59, lon: 76.55, band: 'day', last_photo_local: at, time_quality: 'fs_fallback' }),
    cam(5, 'Spare unit', { band: 'older', last_photo_local: at, time_quality: 'exif' }),
  ],
  latest_photos: [
    { camera_code: 'CAM-01', camera_name: 'Nullah crossing', last_photo_local: at, time_quality: 'exif' },
    { camera_code: 'CAM-04', camera_name: 'Salt lick', last_photo_local: at, time_quality: 'fs_fallback' },
  ],
}
const NOTICES: Notice[] = [{ kind: 'mock_run', severity: 'warning', count: 1 }]

/** Answers only while the real server says the session is alive; otherwise passes its refusal on. */
const whileSignedIn = (body: unknown) => async (route: Route) => {
  const real = await route.fetch({ url: new URL('/api/session', route.request().url()).href })
  await (real.ok() ? route.fulfill({ json: body }) : route.fulfill({ response: real }))
}

export async function mockPending(page: Page): Promise<void> {
  await page.route('**/api/home*', whileSignedIn(HOME))
  await page.route('**/api/notices', whileSignedIn(NOTICES))
}
