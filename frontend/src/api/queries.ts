// One hook per thing the screens read. Everything refreshes when a scan finishes (useSSE.ts).
import { useQuery } from '@tanstack/react-query'

import {
  getAlerts,
  getAllFindings,
  getChanges,
  getChecks,
  getCluster,
  getFinding,
  getHealth,
  getHistory,
  getLastChanges,
  getMap,
  getScanStatus,
} from './client'

// Falls back to slow polling in case the SSE connection drops.
const POLL_MS = 30_000

export const useCluster = () =>
  useQuery({ queryKey: ['cluster'], queryFn: getCluster, refetchInterval: POLL_MS })

export const useHealth = () => useQuery({ queryKey: ['health'], queryFn: getHealth })
export const useMap = () => useQuery({ queryKey: ['map'], queryFn: getMap })
export const useChecks = () => useQuery({ queryKey: ['checks'], queryFn: getChecks })

export const useScanStatus = () =>
  // The button must never get stuck on "Scanning" if the finish event is missed.
  useQuery({ queryKey: ['scanStatus'], queryFn: getScanStatus, refetchInterval: 3000 })

export const useFindings = (muted = false, enabled = true) =>
  useQuery({ queryKey: ['findings', { muted }], queryFn: () => getAllFindings(muted), enabled })

export const useFinding = (id: string, enabled: boolean) =>
  useQuery({
    queryKey: ['finding', id],
    queryFn: () => getFinding(id),
    enabled: enabled && id !== '',
    retry: false,
  })

export const useLastChanges = () =>
  useQuery({ queryKey: ['changes', 'last'], queryFn: getLastChanges })

export const useChanges = (hours: number) =>
  useQuery({ queryKey: ['changes', hours], queryFn: () => getChanges(hours) })

export const useHistory = (hours: number) =>
  useQuery({ queryKey: ['history', hours], queryFn: () => getHistory(hours) })

export const useAlerts = () => useQuery({ queryKey: ['alerts'], queryFn: getAlerts })
