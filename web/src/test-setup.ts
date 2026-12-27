import '@testing-library/jest-dom/vitest'
import { cleanup, configure } from '@testing-library/react'
import { afterEach } from 'vitest'

// Slow CI runners (Windows) need more than the 1 s default for async queries.
configure({ asyncUtilTimeout: 5000 })

afterEach(() => {
  cleanup()
  if (typeof window !== 'undefined') window.sessionStorage.clear()
})
