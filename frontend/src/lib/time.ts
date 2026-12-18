// Human-relative time formatting ("2 minutes ago") without pulling in a date
// library for one function.
export function relativeTime(iso: string | null | undefined): string {
  if (!iso) return 'never'
  const then = new Date(iso).getTime()
  if (Number.isNaN(then)) return 'unknown'
  const now = Date.now()
  const diffMs = now - then
  const diffS = Math.round(diffMs / 1000)

  if (diffS < 5) return 'just now'
  if (diffS < 60) return `${diffS} seconds ago`
  const diffMin = Math.round(diffS / 60)
  if (diffMin < 60) return `${diffMin} minute${diffMin === 1 ? '' : 's'} ago`
  const diffHr = Math.round(diffMin / 60)
  if (diffHr < 24) return `${diffHr} hour${diffHr === 1 ? '' : 's'} ago`
  const diffDay = Math.round(diffHr / 24)
  return `${diffDay} day${diffDay === 1 ? '' : 's'} ago`
}
