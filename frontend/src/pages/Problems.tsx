import { useMemo, useState } from 'react'
import { useLocation, useParams, useSearchParams } from 'react-router-dom'

import { useCluster, useFinding, useLastChanges } from '../api/queries'
import type { Severity } from '../api/types'
import { SEVERITY_ORDER } from '../api/types'
import { ExportMenu } from '../components/ExportMenu'
import { Mark } from '../components/Mark'
import { ProblemDetail } from '../components/ProblemDetail'
import { ProblemRow } from '../components/ProblemRow'
import { ClusterGate } from '../components/StatusScreens'
import { AREAS, CATEGORIES } from '../lib/areas'
import { describe, matches } from '../lib/problems'
import { SEVERITY_NAME } from '../lib/severity'
import { plural } from '../lib/text'
import { useProblems } from '../lib/useProblems'

const SHOWN = 100

function Content() {
  const { id = '' } = useParams<{ id: string }>()
  const [params, setParams] = useSearchParams()
  const { search } = useLocation()
  const [limit, setLimit] = useState(SHOWN)
  const mutedCount = useCluster().data?.muted_count ?? 0
  const changes = useLastChanges().data
  const newIds = useMemo(() => new Set(changes?.new.map((f) => f.id)), [changes])

  const showMuted = params.get('muted') === '1'
  const severity = params.get('severity') as Severity | null
  const area = params.get('area') ?? ''
  const query = params.get('q') ?? ''

  const { problems, pods, loading, failed } = useProblems(showMuted)
  const set = (key: string, value: string) =>
    setParams(
      (old) => {
        if (value) old.set(key, value)
        else old.delete(key)
        return old
      },
      { replace: true },
    )

  const inScope = problems.filter(
    (p) => (!area || p.findings[0].category === area) && matches(p, query),
  )
  const list = inScope.filter((p) => !severity || p.severity === severity)
  const linked = problems.find((p) => p.findings.some((f) => f.id === id))

  // A link can point at a problem that is muted or already fixed.
  const other = useFinding(id, id !== '' && !loading && !linked)
  const selected = id
    ? (linked ?? (other.data && describe([other.data], pods)))
    : list[0]

  if (loading) return <p className="muted">Loading…</p>
  if (failed) return <p role="alert">The problems could not be loaded. Reload the page to try again.</p>

  return (
    <div className={id ? 'problems open' : 'problems'}>
      <div className="filters">
        <button type="button" className="chip" aria-pressed={!severity} onClick={() => set('severity', '')}>
          All {inScope.length}
        </button>
        {SEVERITY_ORDER.map((s) => {
          const count = inScope.filter((p) => p.severity === s).length
          if (!count && severity !== s) return null
          return (
            <button
              key={s}
              type="button"
              className="chip"
              data-testid={`filter-severity-${s}`}
              aria-pressed={severity === s}
              onClick={() => set('severity', severity === s ? '' : s)}
            >
              <Mark kind={s} />
              {SEVERITY_NAME[s]} {count}
            </button>
          )
        })}
        <select aria-label="Area" value={area} onChange={(e) => set('area', e.target.value)}>
          <option value="">All areas</option>
          {CATEGORIES.map((c) => (
            <option key={c} value={c}>
              {AREAS[c]}
            </option>
          ))}
        </select>
        <input
          type="search"
          aria-label="Search problems"
          placeholder="Search by name, namespace or check"
          data-testid="filter-search"
          value={query}
          onChange={(e) => set('q', e.target.value)}
        />
        {(mutedCount > 0 || showMuted) && (
          <button
            type="button"
            className="chip"
            data-testid="filter-muted"
            aria-pressed={showMuted}
            onClick={() => set('muted', showMuted ? '' : '1')}
          >
            Muted
          </button>
        )}
        <ExportMenu />
      </div>

      <div className="split">
        <section className="panel list" aria-label={showMuted ? 'Muted problems' : 'Problems'}>
          <p className="muted list-note" role="status">
            {list.length === 0
              ? problems.length
                ? 'No problem matches these filters.'
                : showMuted
                  ? 'Nothing is muted.'
                  : 'No problems found.'
              : `${plural(list.length, showMuted ? 'muted problem' : 'problem')}, worst first`}
          </p>
          {list.slice(0, limit).map((p) => (
            <ProblemRow
              key={p.id}
              problem={p}
              to={`/findings/${p.id}${search}`}
              note={p.findings.some((f) => newIds.has(f.id)) && 'New in this scan'}
              current={p === selected}
              brief
            />
          ))}
          {list.length > limit && (
            <button type="button" className="link more" onClick={() => setLimit(limit + SHOWN)}>
              Show {Math.min(SHOWN, list.length - limit)} more
            </button>
          )}
        </section>
        {selected ? (
          <ProblemDetail
            key={selected.id}
            problem={selected}
            backTo={`/findings${search}`}
            opened={id !== ''}
          />
        ) : (
          id !== '' && (
            <p className="panel padded" data-testid="finding-missing">
              {other.isLoading
                ? 'Loading…'
                : 'This problem is no longer known. It was probably fixed a while ago.'}
            </p>
          )
        )}
      </div>
    </div>
  )
}

export function Problems() {
  return (
    <ClusterGate>
      <Content />
    </ClusterGate>
  )
}
