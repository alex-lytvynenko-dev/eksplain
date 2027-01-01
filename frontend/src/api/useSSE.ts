// Opens one EventSource to GET /api/events (backend/src/eksplain/api/sse.py) and refreshes
// what is on screen when a scan starts or finishes. Mounted once, in App.tsx.
import { useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'

import { API_BASE_URL } from './client'

export function useSSE(): void {
  const queryClient = useQueryClient()

  useEffect(() => {
    const source = new EventSource(`${API_BASE_URL}/api/events`)
    source.addEventListener('scan_started', () => {
      void queryClient.invalidateQueries({ queryKey: ['scanStatus'] })
    })
    source.addEventListener('scan_finished', () => {
      void queryClient.invalidateQueries()
    })
    return () => source.close()
  }, [queryClient])
}
