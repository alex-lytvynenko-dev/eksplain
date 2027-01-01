import type { Severity } from '../api/types'

// Each severity has its own shape as well as a colour, so it can be told apart without colour.
export const SHAPES = {
  critical: 'M8 0L16 8L8 16L0 8Z',
  high: 'M8 1L16 15H0Z',
  medium: 'M2 2H14V14H2Z',
  low: 'M8 2A6 6 0 1 0 8 14A6 6 0 1 0 8 2Z',
  info: 'M1 6.5H15V9.5H1Z',
  ok: 'M1 8.5L3.2 6.3L6.4 9.5L12.8 3L15 5.2L6.4 14Z',
  none: 'M1 6.5H15V9.5H1Z',
} as const

export type MarkKind = keyof typeof SHAPES

export const SEVERITY_NAME: Record<Severity, string> = {
  critical: 'Critical',
  high: 'High',
  medium: 'Medium',
  low: 'Low',
  info: 'Info',
}

// Mirrors _SEVERITY_WEIGHTS in backend/src/eksplain/api/routes.py.
export const SEVERITY_COST: Record<Severity, number> = {
  critical: 25,
  high: 10,
  medium: 3,
  low: 1,
  info: 0,
}

export function scoreVerdict(score: number): string {
  if (score < 40) return 'Needs attention now'
  if (score <= 75) return 'Needs work'
  return 'Healthy'
}
