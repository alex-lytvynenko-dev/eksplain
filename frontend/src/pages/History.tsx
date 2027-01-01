import { useState } from 'react'
import { Link } from 'react-router-dom'

import { useChanges, useHealth, useHistory } from '../api/queries'
import type { Finding } from '../api/types'
import { AlertsPanel } from '../components/AlertsPanel'
import { ProblemRow } from '../components/ProblemRow'
import { ScoreChart } from '../components/ScoreChart'
import { groupFindings } from '../lib/problems'
import { relativeTime } from '../lib/time'
import { useProblems } from '../lib/useProblems'

const RANGES = [
  { label: 'Last 24 hours', hours: 24 },
  { label: 'Last 7 days', hours: 24 * 7 },
]
const SHOWN = 20

function ChangeList({ title, empty, findings, time }: { title: string; empty: string; findings: Finding[]; time: (f: Finding) => string }) {
  const { pods } = useProblems()
  const [all, setAll] = useState(false)
  const problems = groupFindings(findings, pods)
  return (
    <section className="panel">
      <div className="panel-head">
        <h2>{title}</h2>
        <span className="muted">{problems.length}</span>
      </div>
      {problems.length === 0 && <p className="muted padded">{empty}</p>}
      {problems.slice(0, all ? undefined : SHOWN).map((p) => (
        <ProblemRow key={p.id} problem={p} to={`/findings/${p.id}`} note={time(p.findings[0])} brief />
      ))}
      {!all && problems.length > SHOWN && (
        <button type="button" className="link more" onClick={() => setAll(true)}>
          Show all {problems.length}
        </button>
      )}
    </section>
  )
}

export function History() {
  const [range, setRange] = useState(0)
  const { hours } = RANGES[range]
  const history = useHistory(hours)
  const changes = useChanges(hours)
  const health = useHealth().data

  if (history.isError || changes.isError) {
    return <p role="alert">The history could not be loaded. Reload the page to try again.</p>
  }
  const points = history.data?.points ?? []

  return (
    <div className="stack">
      <div className="filters">
        {RANGES.map(({ label }, i) => (
          <button
            key={label}
            type="button"
            className="chip"
            aria-pressed={range === i}
            onClick={() => setRange(i)}
          >
            {label}
          </button>
        ))}
      </div>
      {health?.history_persistent === false && (
        <p className="panel padded" data-testid="history-not-kept">
          The history is lost when Eksplain restarts, because it has no storage.{' '}
          <a
            href="https://github.com/alex-lytvynenko-dev/eksplain/blob/main/docs/dashboard.md#keeping-the-history"
            target="_blank"
            rel="noreferrer"
          >
            How to keep it
          </a>
        </p>
      )}
      <section className="panel" data-testid="score-history">
        <div className="panel-head">
          <h2>Health score</h2>
        </div>
        {points.length > 1 ? (
          <ScoreChart points={points} />
        ) : (
          <p className="muted padded">
            {history.data ? 'The line starts after the second scan.' : 'Loading…'}
          </p>
        )}
      </section>
      {changes.data && (
        <div className="columns even">
          <ChangeList
            title="New problems"
            empty="Nothing new in this time."
            findings={changes.data.new}
            time={(f) => `Found ${relativeTime(f.first_seen)}`}
          />
          <ChangeList
            title="Fixed problems"
            empty="Nothing was fixed in this time."
            findings={changes.data.resolved}
            time={(f) => `Gone ${relativeTime(f.resolved_at)}`}
          />
        </div>
      )}
      <AlertsPanel />
      <p className="muted">
        Muted problems are left out. <Link to="/findings?muted=1">See muted problems</Link>
      </p>
    </div>
  )
}
