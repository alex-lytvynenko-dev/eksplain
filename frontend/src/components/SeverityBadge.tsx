import type { Severity } from '../api/types'
import { SEVERITY_CLASSES, SEVERITY_LABEL } from './severity'

export function SeverityBadge({ severity }: { severity: Severity }) {
  const classes = SEVERITY_CLASSES[severity]
  return (
    <span
      data-testid="severity-badge"
      data-severity={severity}
      className={`inline-block rounded-full px-2.5 py-0.5 text-xs font-semibold uppercase tracking-wide ${classes.solid}`}
    >
      {SEVERITY_LABEL[severity]}
    </span>
  )
}
