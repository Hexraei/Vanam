import { QueryClient } from '@tanstack/react-query'
import { ApiError } from './api/client'

/** Offline LAN tool: no refetch on focus, and never retry client (4xx) failures. */
export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        refetchOnWindowFocus: false,
        retry: (failureCount, error) => {
          if (error instanceof ApiError && error.status >= 400 && error.status < 500) return false
          return failureCount < 1
        },
      },
    },
  })
}
