import { QueryClient } from '@tanstack/react-query'
import { describe, expect, it } from 'vitest'
import { getUndo, offerUndo } from '../review/undoStore'
import { handleSignedOut } from './signedOut'

describe('handleSignedOut', () => {
  it('drops cached data and any pending undo', () => {
    const client = new QueryClient()
    client.setQueryData(['event', 7, 'review'], { id: 7 })
    offerUndo({ eventId: 7, actionId: 70 })
    handleSignedOut(client)
    expect(client.getQueryData(['event', 7, 'review'])).toBeUndefined()
    expect(client.getQueryData(['session'])).toBeNull()
    expect(getUndo()).toBeNull()
  })
})
