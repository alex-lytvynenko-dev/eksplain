// Single source of truth for severity color-coding, reused across stat tiles, the
// findings table, and the detail page (SPEC §5 asks for "consistent" severity
// color-coding).
import type { Severity } from '../api/types'

export const SEVERITY_LABEL: Record<Severity, string> = {
  critical: 'Critical',
  high: 'High',
  medium: 'Medium',
  low: 'Low',
  info: 'Info',
}

// Tailwind classes per severity: background + text for solid badges/tiles, and a
// lighter variant for table rows / borders.
export const SEVERITY_CLASSES: Record<Severity, { solid: string; soft: string; text: string }> = {
  critical: {
    solid: 'bg-red-600 text-white',
    soft: 'bg-red-50 dark:bg-red-950/40',
    text: 'text-red-700 dark:text-red-400',
  },
  high: {
    solid: 'bg-orange-500 text-white',
    soft: 'bg-orange-50 dark:bg-orange-950/40',
    text: 'text-orange-700 dark:text-orange-400',
  },
  medium: {
    solid: 'bg-amber-400 text-black',
    soft: 'bg-amber-50 dark:bg-amber-950/40',
    text: 'text-amber-700 dark:text-amber-400',
  },
  low: {
    solid: 'bg-sky-500 text-white',
    soft: 'bg-sky-50 dark:bg-sky-950/40',
    text: 'text-sky-700 dark:text-sky-400',
  },
  info: {
    solid: 'bg-slate-400 text-white',
    soft: 'bg-slate-50 dark:bg-slate-900/40',
    text: 'text-slate-600 dark:text-slate-400',
  },
}

// Health score color bands (SPEC §5: red < 40, yellow 40-75, green > 75).
export function healthScoreBand(score: number): { label: string; classes: string } {
  if (score < 40) return { label: 'Critical', classes: 'text-red-600 dark:text-red-400' }
  if (score <= 75) return { label: 'Degraded', classes: 'text-amber-600 dark:text-amber-400' }
  return { label: 'Healthy', classes: 'text-emerald-600 dark:text-emerald-400' }
}

export function healthScoreRingColor(score: number): string {
  if (score < 40) return 'stroke-red-500'
  if (score <= 75) return 'stroke-amber-500'
  return 'stroke-emerald-500'
}
