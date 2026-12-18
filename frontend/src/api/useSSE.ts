// Opens an EventSource to GET /api/events (backend/src/eksplain/api/sse.py) and
// invalidates the relevant TanStack Query caches on scan_started / scan_finished /
// finding_update so the UI refreshes live without polling.
//
// Mounted once near the root (see App.tsx) so every page benefits from the same
// connection rather than each page opening its own EventSource.
import { useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'

import { API_BASE_URL } from './client'
import { queryKeys } from './queryKeys'

const SSE_EVENTS = ['scan_started', 'scan_finished', 'finding_update'] as const

export function useSSE(): void {
  const queryClient = useQueryClient()

  useEffect(() => {
    const source = new EventSource(`${API_BASE_URL}/api/events`)

    const invalidate = () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.cluster })
      queryClient.invalidateQueries({ queryKey: queryKeys.scanStatus })
      queryClient.invalidateQueries({ queryKey: queryKeys.health })
      // Findings queries are keyed by their filter object
      // (queryKeys.findings(query)); invalidate every variant by matching on the
      // shared 'findings' prefix rather than one specific filter combination.
      queryClient.invalidateQueries({ queryKey: ['findings'] })
    }

    const listeners = SSE_EVENTS.map((event) => {
      const handler = () => invalidate()
      source.addEventListener(event, handler)
      return { event, handler }
    })

    return () => {
      for (const { event, handler } of listeners) {
        source.removeEventListener(event, handler)
      }
      source.close()
    }
  }, [queryClient])
}
