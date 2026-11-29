import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { LabelView } from '../api/types'
import { LabelName } from './LabelName'

describe('LabelName', () => {
  it('unmapped label shows raw string', () => {
    const label: LabelView = { key: 'muntiacus', common: null, scientific: null, raw: 'Muntiacus sp.' }
    const { container } = render(<LabelName label={label} />)
    expect(screen.getByText('Muntiacus sp.')).toBeInTheDocument()
    expect(container.querySelector('i, em')).toBeNull()
  })

  it('mapped label shows common name with scientific name in italics below', () => {
    const label: LabelView = { key: 'axis', common: 'Spotted deer', scientific: 'Axis axis', raw: 'axis_axis' }
    render(<LabelName label={label} />)
    expect(screen.getByText('Spotted deer')).toBeInTheDocument()
    expect(screen.getByText('Axis axis')).toHaveClass('italic')
    expect(screen.queryByText('axis_axis')).toBeNull()
  })
})
