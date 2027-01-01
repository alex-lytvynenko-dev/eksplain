import { useMemo } from 'react'

import { useFindings, useMap } from '../api/queries'
import type { Finding } from '../api/types'
import { groupFindings, indexPods } from './problems'

const NONE: Finding[] = []

/** The current problems, worst first. Muted ones only when asked for. */
export function useProblems(muted = false, enabled = true) {
  const findings = useFindings(muted, enabled)
  const map = useMap()
  const pods = useMemo(() => indexPods(map.data), [map.data])
  const problems = useMemo(
    () => groupFindings(findings.data ?? NONE, pods),
    [findings.data, pods],
  )
  return {
    problems,
    findings: findings.data ?? NONE,
    pods,
    // The map names the workloads, so wait for it, but do without it if it fails.
    loading: findings.isLoading || map.isLoading,
    failed: findings.isError && !findings.data,
  }
}
