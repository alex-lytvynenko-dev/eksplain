// Centralized TanStack Query cache keys so useSSE.ts and the pages/components
// invalidate exactly the same keys they fetch with.
import type { FindingsQuery } from './types'

export const queryKeys = {
  health: ['health'] as const,
  cluster: ['cluster'] as const,
  scanStatus: ['scanStatus'] as const,
  checks: ['checks'] as const,
  findings: (query: FindingsQuery) => ['findings', query] as const,
  finding: (id: string) => ['finding', id] as const,
}
