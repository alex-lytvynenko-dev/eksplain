import { useState } from 'react'
import { Link } from 'react-router-dom'

import { useChecks } from '../api/queries'
import type { CheckMeta } from '../api/types'
import { Mark } from '../components/Mark'
import { ClusterGate } from '../components/StatusScreens'
import { AREAS, CATEGORIES, checkLooksFor, checkName } from '../lib/areas'
import type { MarkKind } from '../lib/severity'
import { plural } from '../lib/text'

const RESULTS: Record<CheckMeta['result'], { kind: MarkKind; text: string }> = {
  problems: { kind: 'high', text: 'Problems found' },
  failed: { kind: 'critical', text: 'Stopped with an error' },
  partial: { kind: 'none', text: 'Partly checked' },
  skipped: { kind: 'none', text: 'Skipped' },
  not_run: { kind: 'none', text: 'Not run yet' },
  passed: { kind: 'ok', text: 'Passed' },
}
// What needs a look comes first.
const ORDER = Object.keys(RESULTS) as CheckMeta['result'][]

const REASONS: Record<NonNullable<CheckMeta['reason']>, string> = {
  cluster_unreadable: 'The cluster could not be read.',
  aws_off: 'Needs AWS, which is not set up.',
  no_permission: 'Eksplain may not list these objects. Upgrade its Helm chart or give its account read access.',
  aws_unreachable: 'Needs AWS, which did not answer.',
  error: 'Its result is unknown. The Eksplain log has the details.',
}

const TABS: { label: string; results: CheckMeta['result'][] }[] = [
  { label: 'All', results: ORDER },
  { label: 'With problems', results: ['problems'] },
  { label: 'Passed', results: ['passed'] },
  { label: 'Not fully checked', results: ['failed', 'partial', 'skipped', 'not_run'] },
]

function Content() {
  const { data: checks, isError } = useChecks()
  const [tab, setTab] = useState(0)
  if (isError) return <p role="alert">The checks could not be loaded. Reload the page to try again.</p>
  if (!checks) return <p className="muted">Loading…</p>

  const inTab = (results: CheckMeta['result'][]) => checks.filter((c) => results.includes(c.result))
  const shown = inTab(TABS[tab].results).toSorted(
    (a, b) =>
      ORDER.indexOf(a.result) - ORDER.indexOf(b.result) ||
      CATEGORIES.indexOf(a.category) - CATEGORIES.indexOf(b.category),
  )

  return (
    <div className="stack">
      <div className="filters">
        {TABS.map(({ label, results }, i) => (
          <button
            key={label}
            type="button"
            className="chip"
            aria-pressed={tab === i}
            onClick={() => setTab(i)}
          >
            {label} {inTab(results).length}
          </button>
        ))}
      </div>
      <div className="panel">
        <table data-testid="checks-table">
          <thead>
            <tr>
              <th scope="col">Check</th>
              <th scope="col" className="wide-only">
                Area
              </th>
              <th scope="col">Last result</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((check) => {
              const { kind, text } = RESULTS[check.result]
              return (
                <tr key={check.id} data-check-id={check.id} data-result={check.result}>
                  <th scope="row">
                    {checkName(check.id, check.title)}
                    <span className="muted">{checkLooksFor(check.id)}</span>
                  </th>
                  <td className="wide-only">{AREAS[check.category]}</td>
                  <td>
                    <span className={`result ${kind}`}>
                      <Mark kind={kind} />
                      {text}
                    </span>
                    {check.findings_count > 0 && (
                      <Link to={`/findings?q=${encodeURIComponent(check.id)}`}>
                        See {plural(check.findings_count, 'object')}
                      </Link>
                    )}
                    {check.reason && <span className="muted">{REASONS[check.reason]}</span>}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
        {shown.length === 0 && <p className="muted padded">No checks here.</p>}
      </div>
    </div>
  )
}

export function Checks() {
  return (
    <ClusterGate>
      <Content />
    </ClusterGate>
  )
}
