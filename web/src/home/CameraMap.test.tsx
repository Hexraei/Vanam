import { describe, expect, it } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { t } from '../i18n'
import type { CameraPoint } from './data'
import { CameraMap } from './CameraMap'

const cam = (over: Partial<CameraPoint> & Pick<CameraPoint, 'id' | 'code'>): CameraPoint => ({
  name: null, lat: null, lon: null, last_photo_local: null, time_quality: null, band: 'none', ...over,
})

/** A cols x rows lattice: lon grows to the right, lat falls going down the screen. */
function lattice(cols: number, rows: number): CameraPoint[] {
  const out: CameraPoint[] = []
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const id = r * cols + c + 1
      out.push(cam({ id, code: `C${id}`, name: `Cam ${id}`, lat: 20 - r * 0.1, lon: 70 + c * 0.1, band: 'day' }))
    }
  }
  return out
}

const tabbables = (root: HTMLElement) =>
  [...root.querySelectorAll<HTMLElement>('[tabindex]')].filter((e) => e.tabIndex >= 0)
const group = () => screen.getByRole('group', { name: t('home.camera_map_title') })
const current = () => document.activeElement as HTMLElement

describe('CameraMap keyboard (one tab stop)', () => {
  it('500 cameras expose exactly one tabbable element in the map', () => {
    const { container } = render(<CameraMap cameras={lattice(25, 20)} />)
    expect(container.querySelectorAll('.map__marker')).toHaveLength(500)
    expect(tabbables(container)).toHaveLength(1)
    expect(tabbables(container)[0]).toHaveClass('map__marker')
  })

  it('Tab enters on the first marker and the next Tab leaves the map', async () => {
    const user = userEvent.setup()
    render(<><button>before</button><CameraMap cameras={lattice(5, 4)} /><button>after</button></>)
    await user.click(screen.getByText('before'))
    await user.tab()
    expect(current()).toHaveAccessibleName(/Cam 1:/)
    await user.tab()
    expect(current()).toHaveTextContent('after')
  })

  it('arrow keys move the roving marker spatially', async () => {
    const user = userEvent.setup()
    const { container } = render(<CameraMap cameras={lattice(5, 4)} />)
    await user.tab()
    await user.keyboard('{ArrowRight}')
    expect(current()).toHaveAccessibleName(/Cam 2:/)
    await user.keyboard('{ArrowDown}')
    expect(current()).toHaveAccessibleName(/Cam 7:/)
    await user.keyboard('{ArrowLeft}')
    expect(current()).toHaveAccessibleName(/Cam 6:/)
    await user.keyboard('{ArrowUp}')
    expect(current()).toHaveAccessibleName(/Cam 1:/)
    await user.keyboard('{ArrowLeft}{ArrowUp}')
    expect(current()).toHaveAccessibleName(/Cam 1:/)
    const stops = tabbables(container)
    expect(stops).toHaveLength(1)
    expect(stops[0]).toBe(current())
  })

  it('Home and End jump to the first and last marker', async () => {
    const user = userEvent.setup()
    const { container } = render(<CameraMap cameras={lattice(5, 4)} />)
    await user.tab()
    await user.keyboard('{End}')
    expect(current()).toHaveAccessibleName(/Cam 20:/)
    expect(tabbables(container)).toEqual([current()])
    await user.keyboard('{Home}')
    expect(current()).toHaveAccessibleName(/Cam 1:/)
  })

  it('Enter and Space show the marker tooltip; Escape leaves the group', async () => {
    const user = userEvent.setup()
    const { container } = render(<><CameraMap cameras={lattice(3, 2)} /><button>after</button></>)
    await user.tab()
    await user.keyboard('{ArrowRight}')
    await user.keyboard('{Enter}')
    expect(container.querySelector('.map__tip')?.textContent).toMatch(/Cam 2/)
    await user.keyboard(' ')
    expect(container.querySelector('.map__tip')?.textContent).toMatch(/Cam 2/)
    await user.keyboard('{Escape}')
    expect(container.querySelector('.map__marker:focus')).toBeNull()
    expect(container.querySelector('.map__tip')).toBeNull()
    // the roving stop is remembered for the next entry
    await user.tab()
    expect(current()).toHaveAccessibleName(/Cam 2:/)
  })

  it('0 and 1 plotted cameras do not crash', async () => {
    const user = userEvent.setup()
    const none = render(<CameraMap cameras={[]} />)
    expect(tabbables(none.container)).toHaveLength(0)
    none.unmount()
    const one = render(<CameraMap cameras={[cam({ id: 1, code: 'A', name: 'Only', lat: 1, lon: 2 })]} />)
    await user.tab()
    await user.keyboard('{ArrowRight}{ArrowDown}{Home}{End}{Enter}')
    expect(current()).toHaveAccessibleName(/Only/)
    expect(tabbables(one.container)).toHaveLength(1)
  })

  it('unplotted cameras stay in the list and never take a tab stop', () => {
    const cams = [...lattice(3, 2), cam({ id: 99, code: 'X', name: 'Nowhere' })]
    const { container } = render(<CameraMap cameras={cams} />)
    expect(tabbables(container)).toHaveLength(1)
    expect(within(container).getByText('Nowhere')).toBeInTheDocument()
    expect(container.querySelectorAll('.map__marker')).toHaveLength(6)
    expect(group()).toBeInTheDocument()
  })

  it('coincident markers are all reachable by keyboard', async () => {
    const user = userEvent.setup()
    const spot = { lat: 5, lon: 6, band: 'day' as const }
    const cams = [cam({ id: 1, code: 'A', name: 'Twin A', ...spot }), cam({ id: 2, code: 'B', name: 'Twin B', ...spot }),
      cam({ id: 3, code: 'C', name: 'Twin C', ...spot })]
    render(<CameraMap cameras={cams} />)
    await user.tab()
    await user.keyboard('{End}')
    expect(current()).toHaveAccessibleName(/Twin C:/)
    await user.keyboard('{Home}')
    expect(current()).toHaveAccessibleName(/Twin A:/)
    await user.keyboard('{ArrowRight}')
    expect(current()).toHaveAccessibleName(/Twin B:/)
    await user.keyboard('{ArrowDown}')
    expect(current()).toHaveAccessibleName(/Twin C:/)
    await user.keyboard('{ArrowUp}')
    expect(current()).toHaveAccessibleName(/Twin B:/)
  })
})
