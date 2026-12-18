import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'

import { getFinding } from '../api/client'
import { queryKeys } from '../api/queryKeys'
import { EvidenceView } from '../components/EvidenceView'
import { SeverityBadge } from '../components/SeverityBadge'

export function FindingDetail() {
  const { id } = useParams<{ id: string }>()
  const findingQuery = useQuery({
    queryKey: queryKeys.finding(id ?? ''),
    queryFn: () => getFinding(id ?? ''),
    enabled: Boolean(id),
  })

  if (findingQuery.isLoading) {
    return <div className="text-slate-500">Loading…</div>
  }

  if (findingQuery.isError || !findingQuery.data) {
    return (
      <div className="flex flex-col gap-3">
        <div className="text-red-600">Finding not found.</div>
        <Link to="/findings" className="text-indigo-600 hover:underline dark:text-indigo-400">
          Back to findings
        </Link>
      </div>
    )
  }

  const finding = findingQuery.data
  const { kind, namespace, name } = finding.resource

  return (
    <div className="flex flex-col gap-6" data-testid="finding-detail">
      <div>
        <Link to="/findings" className="text-sm text-indigo-600 hover:underline dark:text-indigo-400">
          ← Back to findings
        </Link>
      </div>

      <div className="rounded-lg border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
        <div className="mb-3 flex flex-wrap items-center gap-3">
          <SeverityBadge severity={finding.severity} />
          <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-600 dark:bg-slate-800 dark:text-slate-300">
            {finding.category}
          </span>
          <span className="font-mono text-xs text-slate-400">{finding.check_id}</span>
        </div>
        <h1 className="text-xl font-bold" data-testid="finding-title">
          {finding.title}
        </h1>
        <div className="mt-2 text-sm text-slate-500 dark:text-slate-400">
          {kind} <span className="font-mono">{namespace ? `${namespace}/${name}` : name}</span>
        </div>
        <div className="mt-1 text-xs text-slate-400">
          Detected {new Date(finding.timestamp).toLocaleString()}
        </div>
      </div>

      <div className="rounded-lg border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
        <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
          Evidence
        </h2>
        <EvidenceView evidence={finding.evidence} />
      </div>

      <div className="grid gap-6 sm:grid-cols-2">
        <div className="rounded-lg border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
            Probable cause
          </h2>
          <p className="text-sm">{finding.probable_cause}</p>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
            Remediation
          </h2>
          <p className="text-sm" data-testid="finding-remediation">
            {finding.remediation}
          </p>
        </div>
      </div>

      <div className="rounded-lg border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
        <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
          Documentation
        </h2>
        {/* docs_link points at a repo-relative doc fragment (docs/checks.md#<anchor>),
            not a live URL — rendering it as a real <a href> would be a broken link
            in the deployed dashboard. Shown as plain, copyable text with a tooltip
            explaining what it is, so the information isn't silently dropped. */}
        <p
          className="cursor-help font-mono text-sm text-slate-500 underline decoration-dotted dark:text-slate-400"
          title="Repo-relative doc reference (docs/checks.md), not a live link"
          data-testid="finding-docs-link"
        >
          {finding.docs_link}
        </p>
      </div>
    </div>
  )
}
