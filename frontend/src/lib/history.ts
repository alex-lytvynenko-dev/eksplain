import type { HistoryPoint } from '../api/types'

/** Some checks could not run in this scan, so its score may be too high. */
export const isIncomplete = (point: HistoryPoint) =>
  point.aws_skipped === true || (point.failed_checks ?? 0) > 0
