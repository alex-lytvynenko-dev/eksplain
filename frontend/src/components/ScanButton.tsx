import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { getScanStatus, postScan } from '../api/client'
import { queryKeys } from '../api/queryKeys'

export function ScanButton() {
  const queryClient = useQueryClient()

  const statusQuery = useQuery({
    queryKey: queryKeys.scanStatus,
    queryFn: getScanStatus,
    // Falls back to polling every 3s in case the SSE connection drops — the
    // button must never get stuck showing "Scanning..." forever.
    refetchInterval: 3000,
  })

  const scanMutation = useMutation({
    mutationFn: postScan,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.scanStatus })
    },
  })

  const isScanning = statusQuery.data?.state === 'running' || scanMutation.isPending

  return (
    <button
      type="button"
      data-testid="scan-now-button"
      disabled={isScanning}
      onClick={() => scanMutation.mutate()}
      className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-indigo-500 disabled:cursor-not-allowed disabled:bg-slate-400"
    >
      {isScanning ? 'Scanning…' : 'Scan now'}
    </button>
  )
}
