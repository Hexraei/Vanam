import { screen } from '@testing-library/react'
import { Route, useLocation } from 'react-router'
import { describe, expect, it } from 'vitest'
import { renderWith } from '../test/render'
import { RequireSession } from './RequireSession'

function Where() {
  const loc = useLocation()
  return <span data-testid="where">{loc.pathname}{loc.search}</span>
}

describe('RequireSession', () => {
  it('signed-out redirect keeps the query string', async () => {
    renderWith(<RequireSession />, { session: null, path: '/review/5?mode=second_review',
                                    routes: <Route path="/login" element={<Where />} /> })
    expect(await screen.findByTestId('where')).toHaveTextContent(
      `/login?next=${encodeURIComponent('/review/5?mode=second_review')}`)
  })
})
