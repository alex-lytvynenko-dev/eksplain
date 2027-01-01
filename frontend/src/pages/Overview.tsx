import { Link } from 'react-router-dom'

import { useChecks, useCluster, useHistory, useLastChanges, useMap, useScanStatus } from '../api/queries'
import type { CheckMeta, HistoryPoint } from '../api/types'
import { SEVERITY_ORDER } from '../api/types'
import { Fleet } from '../components/Fleet'
import { Mark } from '../components/Mark'
import { ProblemRow } from '../components/ProblemRow'
import { ClusterGate } from '../components/StatusScreens'
import { AREAS, CATEGORIES } from '../lib/areas'
import type { Problem } from '../lib/problems'
import { isIncomplete } from '../lib/history'
import type { MarkKind } from '../lib/severity'
import { SEVERITY_NAME, scoreVerdict } from '../lib/severity'
import { plural } from '../lib/text'
import { useIsPhone } from '../lib/useIsPhone'
import { useProblems } from '../lib/useProblems'

const SHOWN_PROBLEMS = 5

function scoreChange(points: HistoryPoint[]): string {
  const last = points.slice(-2)
  const [before, now] = last.map((p) => p.health_score)
  if (typeof before !== 'number' || typeof now !== 'number') return 'Compared from the next scan on'
  // Skipped checks find nothing, which would look like an improvement.
  if (last.some(isIncomplete) && before !== now) return 'Not comparable: some checks were skipped'
  if (before === now) return 'Same as the last scan'
  return `${now > before ? 'Up' : 'Down'} ${Math.abs(now - before)} since the last scan`
}

function Score({ score, problems }: { score: number; problems: Problem[] }) {
  const history = useHistory(1).data
  const counts = SEVERITY_ORDER.map((severity) => ({
    severity,
    count: problems.filter((p) => p.severity === severity).length,
  }))
  return (
    <div className="score">
      <p className="score-line">
        <span className="number" data-testid="health-score-value">
          {score}
        </span>{' '}
        <span className="muted">out of 100</span>
      </p>
      <div>
        <h2>{scoreVerdict(score)}</h2>
        {history && <p className="muted">{scoreChange(history.points)}</p>}
      </div>
      <ul>
        {counts
          // Info is a note and does not lower the score.
          .filter(({ severity, count }) => count > 0 && severity !== 'info')
          .map(({ severity, count }) => (
            <li key={severity}>
              <Link
                to={`/findings?severity=${severity}`}
                data-testid={`severity-tile-${severity}`}
                data-count={count}
              >
                <Mark kind={severity} size={15} />
                {SEVERITY_NAME[severity]}, {plural(count, 'problem')}
              </Link>
            </li>
          ))}
      </ul>
    </div>
  )
}

function Areas({ problems, checks }: { problems: Problem[]; checks: CheckMeta[] }) {
  return (
    <section className="panel areas" data-testid="category-breakdown">
      <h2>By area</h2>
      <ul>
        {CATEGORIES.map((category) => {
          const found = problems.filter(
            (p) => p.findings[0].category === category && p.severity !== 'info',
          )
          const own = checks.filter((c) => c.category === category)
          const unsure = own.filter((c) => c.result !== 'passed' && c.result !== 'problems')
          let kind: MarkKind = 'ok'
          let text = 'All clear'
          if (found.length) {
            kind = found[0].severity
            text = plural(found.length, 'problem')
          } else if (own.some((c) => c.findings_count > 0)) {
            kind = 'none'
            text = 'Muted'
          } else if (unsure.length) {
            kind = 'none'
            text = unsure.length === own.length ? 'Not checked' : 'Partly checked'
          }
          return (
            <li key={category}>
              <Link to={found.length ? `/findings?area=${category}` : '/checks'}>
                {AREAS[category]}
                <span className={kind}>
                  {text} <Mark kind={kind} />
                </span>
              </Link>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

function skippedText(skipped: CheckMeta[]): string {
  const many = `${plural(skipped.length, 'check')} ${skipped.length === 1 ? 'was' : 'were'} skipped`
  if (skipped.every((c) => c.reason === 'no_permission')) {
    return `Eksplain may not list some objects, so ${many}.`
  }
  if (skipped.some((c) => c.reason === 'aws_off')) {
    return `AWS is not set up, so ${many}. The score covers Kubernetes only.`
  }
  return `AWS did not answer, so ${many}. The score covers Kubernetes only.`
}

function Content() {
  const cluster = useCluster().data
  const map = useMap().data
  const checks = useChecks().data ?? []
  const scanning = useScanStatus().data?.state === 'running'
  const newIds = new Set(useLastChanges().data?.new.map((f) => f.id))
  const phone = useIsPhone()
  const { problems, loading, failed } = useProblems()

  if (loading) return <p className="muted">Loading…</p>
  if (failed) return <p role="alert">The problems could not be loaded. Reload the page to try again.</p>

  const skipped = checks.filter((c) => c.result === 'skipped')
  const crashed = checks.filter((c) => c.result === 'failed')
  const muted = cluster?.muted_count ?? 0
  const passed = checks.filter((c) => c.result === 'passed').length
  // An info finding, such as AWS not answering, is a note and not a fault.
  const clear = !problems.some((p) => p.severity !== 'info')

  return (
    <div className="stack">
      <div className={scanning ? 'frame scanning' : 'frame'}>
        <div className="hero">
          {typeof cluster?.health_score === 'number' && (
            <Score score={cluster.health_score} problems={problems} />
          )}
          {map && !phone && <Fleet map={map} problems={problems} />}
        </div>
      </div>

      {skipped.length > 0 && (
        <p className="panel padded" data-testid="degraded-notice">
          {skippedText(skipped)} <Link to="/checks">See which</Link>
        </p>
      )}
      {crashed.length > 0 && (
        <p className="panel padded">
          {plural(crashed.length, 'check')} stopped with an error, so its result is unknown.{' '}
          <Link to="/checks">See which</Link>
        </p>
      )}

      {clear && (
        <section className="panel padded spread" data-testid="all-clear">
          <div>
            <h2>{passed === checks.length ? `All ${passed} checks passed` : 'No problems found'}</h2>
            <p className="muted">
              {passed === checks.length
                ? 'Everything Eksplain knows how to check was read in the last scan, and nothing is wrong.'
                : `${passed} of ${checks.length} checks passed.`}
              {muted > 0 && ` ${plural(muted, 'finding')} muted.`}
            </p>
          </div>
          <Link to="/checks" className="button">
            See what was checked
          </Link>
        </section>
      )}

      <div className={problems.length ? 'columns' : 'columns single'}>
        {problems.length > 0 && (
          <section className="panel">
            <div className="panel-head">
              <h2>{clear ? 'Good to know' : 'Fix these first'}</h2>
              <Link to="/findings">See all {problems.length}</Link>
            </div>
            {problems.slice(0, SHOWN_PROBLEMS).map((p) => (
              <ProblemRow
                key={p.id}
                problem={p}
                to={`/findings/${p.id}`}
                note={p.findings.some((f) => newIds.has(f.id)) && 'New in this scan'}
              />
            ))}
          </section>
        )}
        {/* On a phone the map would push the problems off the first screen. */}
        {map && phone && (
          <div className="frame">
            <div className="hero">
              <Fleet map={map} problems={problems} />
            </div>
          </div>
        )}
        <Areas problems={problems} checks={checks} />
      </div>
    </div>
  )
}

export function Overview() {
  return (
    <ClusterGate>
      <Content />
    </ClusterGate>
  )
}

