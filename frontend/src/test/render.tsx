import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import type { ReactElement } from 'react'
import { MemoryRouter, Route, Routes } from 'react-router'
import type { Session, Status } from '../api/types'
import en from '../../../src/vanam/web/i18n/en.json'

export const ranger: Session = { user: { id: 1, name: 'rani', role: 'ranger' }, csrf: 'c'.repeat(32) }

export function status(over: Partial<Status> = {}): Status {
  return { mock: false, pending: 3, user: { ...ranger.user, ui_lang: 'en' }, ...over }
}

/** Render with a query cache pre-seeded with session, status and the English catalogue. */
export function renderWith(ui: ReactElement, opts: { path?: string, session?: Session | null,
                                                    status?: Status, routes?: ReactElement } = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } })
  client.setQueryData(['session'], opts.session === undefined ? ranger : opts.session)
  client.setQueryData(['status'], opts.status ?? status())
  client.setQueryData(['i18n', 'en'], { messages: en, ta_reviewed: false })
  const result = render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[opts.path ?? '/']}>
        <Routes>
          <Route path="*" element={ui} />
          {opts.routes}
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>)
  return { ...result, client }
}
