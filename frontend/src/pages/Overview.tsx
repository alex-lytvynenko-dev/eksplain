import { useQuery } from '@tanstack/react-query'

import { getCluster, getFindings, getHealth } from '../api/client'
import { queryKeys } from '../api/queryKeys'
import type { Category } from '../api/types'
import { SEVERITY_ORDER } from '../api/types'
import { HealthScore } from '../components/HealthScore'
import { ScanButton } from '../components/ScanButton'
import { SEVERITY_CLASSES, SEVERITY_LABEL } from '../components/severity'
import { relativeTime } from '../lib/time'

// The findings endpoint paginates (max page size 1000, see
// backend/src/kdiag/api/routes.py) — for this environment's finding volumes one
// page is always enough to compute accurate severity/category breakdowns without
// a dedicated aggregate endpoint.
const OVERVIEW_FINDINGS_QUERY = { limit: 1000, offset: 0 }

function countBy<T extends string>(values: T[]): Partial<Record<T, number>> {
  const counts: Partial<Record<T, number>> = {}
  for (const value of values) {
    counts[value] = (counts[value] ?? 0) + 1
  }
  return counts
}

export function Overview() {
  const clusterQuery = useQuery({ queryKey: queryKeys.cluster, queryFn: getCluster })
  const healthQuery = useQuery({ queryKey: queryKeys.health, queryFn: getHealth })
  const findingsQuery = useQuery({
    queryKey: queryKeys.findings(OVERVIEW_FINDINGS_QUERY),
    queryFn: () => getFindings(OVERVIEW_FINDINGS_QUERY),
  })

  const findings = findingsQuery.data?.items ?? []
  const bySeverity = countBy(findings.map((f) => f.severity))
  const byCategory = countBy(findings.map((f) => f.category))
  const categories = Object.keys(byCategory).sort(
    (a, b) => (byCategory[b as Category] ?? 0) - (byCategory[a as Category] ?? 0),
  ) as Category[]

  // REVIEW.md R9: surface k8s_reachable/aws_reachable visibly rather than relying
  // solely on the eks.aws_unreachable finding (easy to miss) or a deceptively
  // reassuring health score that doesn't reflect "we couldn't see 7 of 19 checks'
  // worth of state this scan".
  const health = healthQuery.data
  const k8sUnreachable = health?.k8s_reachable === false
  const awsUnreachable = health?.aws_reachable === false

  return (
    <div className="flex flex-col gap-6">
      {(k8sUnreachable || awsUnreachable) && (
        <div
          data-testid="degraded-notice"
          className="rounded-lg border border-amber-300 bg-amber-50 p-4 text-sm text-amber-800 dark:border-amber-700 dark:bg-amber-950 dark:text-amber-200"
        >
          {k8sUnreachable
            ? 'Kubernetes cluster unreachable — findings may be stale and this scan could not complete.'
            : 'AWS/EKS checks skipped — the configured AWS endpoint was unreachable this scan. Kubernetes-only findings are still up to date.'}
        </div>
      )}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
        {clusterQuery.isLoading ? (
          <div className="text-slate-500">Loading cluster summary…</div>
        ) : clusterQuery.isError ? (
          <div className="text-red-600">Failed to load cluster summary.</div>
        ) : (
          <HealthScore score={clusterQuery.data?.health_score ?? 0} />
        )}
        <div className="flex flex-col items-end gap-2">
          <div
            className="text-sm text-slate-500 dark:text-slate-400"
            data-testid="last-scan-time"
            data-last-scan-iso={clusterQuery.data?.last_scan_at ?? ''}
          >
            Last scan: {relativeTime(clusterQuery.data?.last_scan_at)}
          </div>
          <ScanButton />
        </div>
      </div>

      <div className="rounded-lg border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
        <h2 className="mb-4 text-sm font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
          Findings by severity
        </h2>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-5" data-testid="severity-stat-tiles">
          {SEVERITY_ORDER.map((severity) => (
            <div
              key={severity}
              data-testid={`severity-tile-${severity}`}
              data-count={bySeverity[severity] ?? 0}
              className={`rounded-lg p-4 ${SEVERITY_CLASSES[severity].soft}`}
            >
              <div className={`text-2xl font-bold ${SEVERITY_CLASSES[severity].text}`}>
                {bySeverity[severity] ?? 0}
              </div>
              <div className={`text-xs font-medium uppercase tracking-wide ${SEVERITY_CLASSES[severity].text}`}>
                {SEVERITY_LABEL[severity]}
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="rounded-lg border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
        <h2 className="mb-4 text-sm font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
          Findings by category
        </h2>
        {categories.length === 0 ? (
          <div className="text-sm text-slate-500">No findings.</div>
        ) : (
          <ul className="flex flex-col gap-2" data-testid="category-breakdown">
            {categories.map((category) => (
              <li
                key={category}
                className="flex items-center justify-between rounded-md bg-slate-50 px-3 py-2 text-sm dark:bg-slate-800"
              >
                <span className="font-medium">{category}</span>
                <span className="font-semibold text-slate-700 dark:text-slate-200">
                  {byCategory[category]}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}
