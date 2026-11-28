import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { renderWith, status } from '../test/render'
import { Shell } from './Shell'

describe('Shell', () => {
  it('mock strip visible when status.mock and has no close button', () => {
    renderWith(<Shell />, { status: status({ mock: true }) })
    const strip = screen.getByTestId('mock-strip')
    expect(strip).toHaveTextContent(/MOCK MODEL OUTPUT/)
    expect(within(strip).queryByRole('button')).toBeNull()
  })

  it('no mock strip when no mock run exists', () => {
    renderWith(<Shell />, { status: status({ mock: false }) })
    expect(screen.queryByTestId('mock-strip')).toBeNull()
  })

  it('rail shows Review for ranger', () => {
    renderWith(<Shell />)
    const rail = screen.getByRole('navigation')
    expect(within(rail).getByRole('link', { name: /Review/ })).toHaveAttribute('href', '/review')
  })

  it('header shows the pending count', () => {
    renderWith(<Shell />, { status: status({ pending: 38 }) })
    expect(screen.getByText('38 left')).toBeInTheDocument()
  })

  it('language menu shows "Tamil text awaiting review" next to Tamil', async () => {
    renderWith(<Shell />)
    await userEvent.click(screen.getByRole('button', { name: /language/i }))
    const tamil = await screen.findByRole('menuitem', { name: /தமிழ்/ })
    expect(tamil).toHaveTextContent('Tamil text awaiting review')
  })
})
