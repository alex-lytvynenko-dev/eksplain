import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'

import { AREAS } from '../lib/areas'
import type { Problem } from '../lib/problems'
import { docsUrl } from '../lib/problems'
import { SEVERITY_NAME } from '../lib/severity'
import { dateTime, relativeTime } from '../lib/time'
import { Mark } from './Mark'
import { MutedNote, MutePanel } from './MutePanel'
import { RichText } from './RichText'
import { Steps } from './Steps'

const SHOWN_OBJECTS = 20

export function ProblemDetail({ problem, backTo, opened }: { problem: Problem; backTo: string; opened: boolean }) {
  const [muting, setMuting] = useState(false)
  const [allObjects, setAllObjects] = useState(false)
  const heading = useRef<HTMLHeadingElement>(null)
  const first = problem.findings[0]
  const objects = allObjects ? problem.findings : problem.findings.slice(0, SHOWN_OBJECTS)
  const firstSeen = problem.findings.map((f) => f.first_seen).sort()[0]

  // After a click in the list, take keyboard and screen reader users to the result.
  useEffect(() => {
    if (opened) heading.current?.focus()
  }, [opened])

  return (
    <article className="panel detail" data-testid="finding-detail">
      <header>
        <Link to={backTo} className="back">
          Back to problems
        </Link>
        <p className="meta">
          <span className={`strong ${problem.severity}`}>
            <Mark kind={problem.severity} /> {SEVERITY_NAME[problem.severity]}
          </span>
          <span>{AREAS[first.category]}</span>
          <span>{problem.where}</span>
          <span title={dateTime(firstSeen)}>First seen {relativeTime(firstSeen)}</span>
        </p>
        <h2 ref={heading} tabIndex={-1} data-testid="finding-title">
          {problem.title}
        </h2>
        <p className="cause">
          <RichText text={problem.cause} />
        </p>
      </header>

      {first.resolved_at && (
        <p className="note">
          Fixed. Eksplain no longer saw this problem at {dateTime(first.resolved_at)}.
        </p>
      )}
      <MutedNote problem={problem} />

      <section>
        <h3>How to fix it</h3>
        <Steps steps={problem.steps} />
      </section>

      {(problem.facts.length > 0 || problem.logs.length > 0) && (
        <section data-testid="evidence-block">
          <h3>What Eksplain saw</h3>
          {problem.findings.length > 1 && (
            <p className="muted">
              In {first.resource.kind} {first.resource.name}
            </p>
          )}
          <dl className="facts">
            {problem.facts.map((f) => (
              <div key={f.label}>
                <dt>{f.label}</dt>
                <dd>{f.value}</dd>
              </div>
            ))}
          </dl>
          {problem.logs.map((log) => (
            <figure key={log.title}>
              <figcaption>{log.title}</figcaption>
              <pre tabIndex={0}>{log.text}</pre>
            </figure>
          ))}
        </section>
      )}

      <section>
        <h3>Affected</h3>
        <ul className="objects">
          {objects.map(({ id, resource }) => (
            <li key={id}>
              {[resource.namespace, resource.kind, resource.name].filter(Boolean).join(' / ')}
            </li>
          ))}
        </ul>
        {objects.length < problem.findings.length && (
          <button type="button" className="link" onClick={() => setAllObjects(true)}>
            Show all {problem.findings.length}
          </button>
        )}
      </section>

      {muting ? (
        <MutePanel problem={problem} onDone={() => setMuting(false)} />
      ) : (
        <footer className="actions">
          {!first.mute && !first.resolved_at && (
            <button type="button" className="chip" onClick={() => setMuting(true)}>
              Mute this problem
            </button>
          )}
          <a href={docsUrl(first)} target="_blank" rel="noreferrer" data-testid="finding-docs-link">
            How this check works
          </a>
        </footer>
      )}
    </article>
  )
}
