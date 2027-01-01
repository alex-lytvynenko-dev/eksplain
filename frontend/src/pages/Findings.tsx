import { useQuery } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'

import { getCluster, getFindings } from '../api/client'
import { queryKeys } from '../api/queryKeys'
import type { Category, Finding, FindingsQuery, Severity } from '../api/types'
import { SEVERITY_ORDER } from '../api/types'
import { ClusterUnreadable } from '../components/ClusterUnreadable'
import { SeverityBadge } from '../components/SeverityBadge'

const CATEGORIES: Category[] = [
  'workload',
  'scheduling',
  'storage',
  'networking',
  'node',
  'eks_control_plane',
  'eks_networking',
  'eks_auth',
  'eks_addons',
]

const PAGE_SIZE = 50

type SortKey = 'severity' | 'timestamp'
type SortDir = 'asc' | 'desc'

function resourceLabel(finding: Finding): string {
  const { kind, namespace, name } = finding.resource
  return namespace ? `${namespace}/${kind}/${name}` : `${kind}/${name}`
}

export function Findings() {
  const [severity, setSeverity] = useState<Severity | ''>('')
  const [category, setCategory] = useState<Category | ''>('')
  const [namespace, setNamespace] = useState('')
  const [checkId, setCheckId] = useState('')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(0)
  const [sortKey, setSortKey] = useState<SortKey>('timestamp')
  const [sortDir, setSortDir] = useState<SortDir>('desc')

  // Server-side filtering via the API's own query params (severity/category/
  // namespace/check_id) rather than fetching everything and filtering client-side
  // — the API already supports it.
  const query: FindingsQuery = useMemo(
    () => ({
      severity: severity || undefined,
      category: category || undefined,
      namespace: namespace || undefined,
      check_id: checkId || undefined,
      limit: PAGE_SIZE,
      offset: page * PAGE_SIZE,
    }),
    [severity, category, namespace, checkId, page],
  )

  const findingsQuery = useQuery({
    queryKey: queryKeys.findings(query),
    queryFn: () => getFindings(query),
  })

  const clusterQuery = useQuery({ queryKey: queryKeys.cluster, queryFn: getCluster })
  const clusterUnreadable = clusterQuery.data?.cluster_readable === false

  const items = useMemo(() => findingsQuery.data?.items ?? [], [findingsQuery.data])
  const total = findingsQuery.data?.total ?? 0

  // Text search is client-side substring match over title/resource name on the
  // currently-loaded page only (simplest reasonable option — the API has no
  // free-text search param; documented here rather than silently scoping search
  // to one page without a note).
  const searched = useMemo(() => {
    const needle = search.trim().toLowerCase()
    if (!needle) return items
    return items.filter(
      (f) =>
        f.title.toLowerCase().includes(needle) || f.resource.name.toLowerCase().includes(needle),
    )
  }, [items, search])

  const sorted = useMemo(() => {
    const copy = [...searched]
    copy.sort((a, b) => {
      let cmp = 0
      if (sortKey === 'severity') {
        cmp = SEVERITY_ORDER.indexOf(a.severity) - SEVERITY_ORDER.indexOf(b.severity)
      } else {
        cmp = new Date(a.timestamp).getTime() - new Date(b.timestamp).getTime()
      }
      return sortDir === 'asc' ? cmp : -cmp
    })
    return copy
  }, [searched, sortKey, sortDir])

  function toggleSort(key: SortKey) {
    if (sortKey === key) {
      setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'))
    } else {
      setSortKey(key)
      setSortDir('asc')
    }
  }

  function sortIndicator(key: SortKey) {
    if (sortKey !== key) return ''
    return sortDir === 'asc' ? ' ▲' : ' ▼'
  }

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE))

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-xl font-bold">Findings</h1>

      {clusterUnreadable && <ClusterUnreadable error={clusterQuery.data?.cluster_error ?? null} />}

      <div className="flex flex-wrap gap-3 rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
        <select
          data-testid="filter-severity"
          value={severity}
          onChange={(e) => {
            setSeverity(e.target.value as Severity | '')
            setPage(0)
          }}
          className="rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-800"
        >
          <option value="">All severities</option>
          {SEVERITY_ORDER.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>

        <select
          data-testid="filter-category"
          value={category}
          onChange={(e) => {
            setCategory(e.target.value as Category | '')
            setPage(0)
          }}
          className="rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-800"
        >
          <option value="">All categories</option>
          {CATEGORIES.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>

        <input
          data-testid="filter-namespace"
          placeholder="Namespace"
          value={namespace}
          onChange={(e) => {
            setNamespace(e.target.value)
            setPage(0)
          }}
          className="rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-800"
        />

        <input
          data-testid="filter-check-id"
          placeholder="check_id"
          value={checkId}
          onChange={(e) => {
            setCheckId(e.target.value)
            setPage(0)
          }}
          className="rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-800"
        />

        <input
          data-testid="filter-search"
          placeholder="Search title or resource…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="ml-auto rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-800"
        />
      </div>

      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
        <table className="w-full min-w-[800px] text-left text-sm" data-testid="findings-table">
          <thead className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500 dark:border-slate-800 dark:text-slate-400">
            <tr>
              <th className="cursor-pointer select-none px-4 py-3" onClick={() => toggleSort('severity')}>
                Severity{sortIndicator('severity')}
              </th>
              <th className="px-4 py-3">Category</th>
              <th className="px-4 py-3">Check</th>
              <th className="px-4 py-3">Resource</th>
              <th className="px-4 py-3">Title</th>
              <th className="cursor-pointer select-none px-4 py-3" onClick={() => toggleSort('timestamp')}>
                Timestamp{sortIndicator('timestamp')}
              </th>
            </tr>
          </thead>
          <tbody>
            {findingsQuery.isLoading ? (
              <tr>
                <td colSpan={6} className="px-4 py-6 text-center text-slate-500">
                  Loading…
                </td>
              </tr>
            ) : sorted.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-4 py-6 text-center text-slate-500">
                  {clusterUnreadable
                    ? 'Nothing to show: the cluster could not be read.'
                    : 'No findings match the current filters.'}
                </td>
              </tr>
            ) : (
              sorted.map((finding) => (
                <tr
                  key={finding.id}
                  data-testid="finding-row"
                  data-check-id={finding.check_id}
                  className="border-b border-slate-100 last:border-0 hover:bg-slate-50 dark:border-slate-800 dark:hover:bg-slate-800/50"
                >
                  <td className="px-4 py-3">
                    <SeverityBadge severity={finding.severity} />
                  </td>
                  <td className="px-4 py-3">{finding.category}</td>
                  <td className="px-4 py-3 font-mono text-xs">{finding.check_id}</td>
                  <td className="px-4 py-3">{resourceLabel(finding)}</td>
                  <td className="px-4 py-3">
                    <Link to={`/findings/${finding.id}`} className="text-indigo-600 hover:underline dark:text-indigo-400">
                      {finding.title}
                    </Link>
                  </td>
                  <td className="px-4 py-3 text-slate-500">
                    {new Date(finding.timestamp).toLocaleString()}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <div className="flex items-center justify-between text-sm text-slate-500">
        <span>
          {total} finding{total === 1 ? '' : 's'} total
        </span>
        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={page === 0}
            onClick={() => setPage((p) => Math.max(0, p - 1))}
            className="rounded-md border border-slate-300 px-3 py-1 disabled:opacity-40 dark:border-slate-700"
          >
            Prev
          </button>
          <span>
            Page {page + 1} / {totalPages}
          </span>
          <button
            type="button"
            disabled={page + 1 >= totalPages}
            onClick={() => setPage((p) => p + 1)}
            className="rounded-md border border-slate-300 px-3 py-1 disabled:opacity-40 dark:border-slate-700"
          >
            Next
          </button>
        </div>
      </div>
    </div>
  )
}
