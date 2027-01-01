import { Link } from 'react-router-dom'

import type { Problem } from '../lib/problems'
import { SEVERITY_NAME } from '../lib/severity'
import { Mark } from './Mark'
import { RichText } from './RichText'

interface Props {
  problem: Problem
  to: string
  note?: string | false
  current?: boolean
  brief?: boolean
}

export function ProblemRow({ problem, to, note, current, brief }: Props) {
  return (
    <Link
      to={to}
      className="row"
      aria-current={current ? 'true' : undefined}
      data-testid="problem-row"
      data-check-id={problem.findings[0].check_id}
      data-severity={problem.severity}
    >
      <Mark kind={problem.severity} size={15} />
      <span className="row-text">
        <span className="row-title">{problem.title}</span>
        {!brief && (
          <span className="row-short">
            <RichText text={problem.short} />
          </span>
        )}
        <span className="meta">
          <span className={problem.severity}>{SEVERITY_NAME[problem.severity]}</span>
          <span>{problem.where}</span>
          {note && <span className="new">{note}</span>}
        </span>
      </span>
    </Link>
  )
}
