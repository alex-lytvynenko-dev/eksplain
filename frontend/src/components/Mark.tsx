import type { MarkKind } from '../lib/severity'
import { SHAPES } from '../lib/severity'

/** The shape and colour that stand for a severity or a check result. Always next to a word. */
export function Mark({ kind, size = 12 }: { kind: MarkKind; size?: number }) {
  return (
    <svg className={`mark ${kind}`} viewBox="0 0 16 16" width={size} height={size} aria-hidden="true">
      <path d={SHAPES[kind]} fill="currentColor" />
    </svg>
  )
}
