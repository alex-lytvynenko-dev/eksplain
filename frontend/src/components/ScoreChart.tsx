import type { KeyboardEvent, PointerEvent } from 'react'
import { useEffect, useRef, useState } from 'react'

import type { HistoryPoint } from '../api/types'
import { isIncomplete } from '../lib/history'
import { plural } from '../lib/text'
import { dateTime } from '../lib/time'

const HEIGHT = 256
const EDGE = { top: 14, right: 18, bottom: 46, left: 40 }
const GRID = [0, 25, 50, 75, 100]

function useWidth() {
  const ref = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    if (!ref.current) return
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(ref.current)
    return () => observer.disconnect()
  }, [])
  return [ref, width] as const
}

const clock = (ms: number) =>
  new Date(ms).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })
const day = (ms: number) =>
  new Date(ms).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })

function skipped(point: HistoryPoint): string {
  if (point.aws_skipped) return 'AWS did not answer, so its checks were skipped'
  return point.failed_checks ? `${plural(point.failed_checks, 'check')} stopped with an error` : ''
}

/** The health score over time. A scan that could not read the cluster leaves a gap. */
export function ScoreChart({ points }: { points: HistoryPoint[] }) {
  const [ref, width] = useWidth()
  const [active, setActive] = useState<number | null>(null)

  const times = points.map((p) => Date.parse(p.at))
  const start = times[0]
  const span = Math.max(times[times.length - 1] - start, 1)
  const x = (ms: number) =>
    EDGE.left + ((ms - start) / span) * Math.max(width - EDGE.left - EDGE.right, 0)
  const y = (score: number) => EDGE.top + (1 - score / 100) * (HEIGHT - EDGE.top - EDGE.bottom)

  // The score holds until the next scan, so draw steps and not slopes.
  // A stretch in which checks were skipped is drawn apart, because its score may be too high.
  const paths = { complete: '', incomplete: '' }
  points.forEach((point, i) => {
    const score = point.health_score
    if (score === null) return
    const from = `${x(times[i])} ${y(score)}`
    const next = points[i + 1]
    const kind = isIncomplete(point) ? 'incomplete' : 'complete'
    paths[kind] += `M${from}`
    if (next && next.health_score !== null) {
      paths[kind] += `H${x(times[i + 1])}`
      paths.complete += `M${x(times[i + 1])} ${y(score)}V${y(next.health_score)}`
    }
  })

  const nearest = (e: PointerEvent<SVGSVGElement>) => {
    const at = e.clientX - e.currentTarget.getBoundingClientRect().left
    let best = 0
    times.forEach((t, i) => {
      if (Math.abs(x(t) - at) < Math.abs(x(times[best]) - at)) best = i
    })
    setActive(best)
  }
  const onKeyDown = (e: KeyboardEvent) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key]
    if (!step) return
    e.preventDefault()
    setActive((i) => Math.min(points.length - 1, Math.max(0, (i ?? points.length - 1) + step)))
  }

  const point = active === null ? undefined : points[active]
  const px = active === null ? 0 : x(times[active])
  const ticks = width > 560 ? [0, 0.25, 0.5, 0.75, 1] : [0, 0.5, 1]
  const long = span > 48 * 3_600_000
  const last = points[points.length - 1]

  return (
    <>
      <div
        className="chart"
        ref={ref}
        role="group"
        tabIndex={0}
        aria-label={`Health score over time, now ${last.health_score ?? 'unknown'}. Use the left and right arrow keys to read each scan.`}
        onKeyDown={onKeyDown}
        onBlur={() => setActive(null)}
      >
        {width > 0 && (
          <svg
            width={width}
            height={HEIGHT}
            aria-hidden="true"
            onPointerMove={nearest}
            onPointerDown={nearest}
            // A finger leaves when it lifts, but the reading should stay.
            onPointerLeave={(e) => e.pointerType === 'mouse' && setActive(null)}
          >
            {GRID.map((v) => (
              <g key={v}>
                <path className="grid" d={`M${EDGE.left} ${y(v)}H${width - EDGE.right}`} />
                <text x={EDGE.left - 10} y={y(v) + 4} textAnchor="end">
                  {v}
                </text>
              </g>
            ))}
            {ticks.map((part, i) => {
              const at = start + part * span
              const at0 = i > 0 ? start + ticks[i - 1] * span : 0
              const label = {
                x: x(at),
                textAnchor: part === 0 ? 'start' : part === 1 ? 'end' : 'middle',
              } as const
              return (
                <g key={part}>
                  <text {...label} y={HEIGHT - 24}>
                    {long ? day(at) : clock(at)}
                  </text>
                  {!long && day(at) !== day(at0) && (
                    <text {...label} y={HEIGHT - 8} className="day">
                      {day(at)}
                    </text>
                  )}
                </g>
              )
            })}
            <path className="line" d={paths.complete} />
            <path className="line incomplete" d={paths.incomplete} />
            {point && (
              <>
                <path className="cursor" d={`M${px} ${EDGE.top}V${HEIGHT - EDGE.bottom}`} />
                {point.health_score !== null && (
                  <circle className="dot" cx={px} cy={y(point.health_score)} r="5" />
                )}
              </>
            )}
          </svg>
        )}
        <div
          className="tooltip"
          role="status"
          hidden={!point}
          style={px > width / 2 ? { right: width - px + 12 } : { left: px + 12 }}
        >
          {point && (
            <>
              <strong>{point.health_score ?? 'No score'}</strong>
              {point.health_score === null && <span>The cluster could not be read</span>}
              <span>
                {point.new} new, {point.resolved} fixed
              </span>
              {skipped(point) && <span className="high">{skipped(point)}</span>}
              <span className="muted">{dateTime(point.at)}</span>
            </>
          )}
        </div>
      </div>
      {points.some(isIncomplete) && (
        <p className="muted chart-note">
          <svg width="28" height="8" aria-hidden="true">
            <path className="line incomplete" d="M0 4H28" />
          </svg>
          Dashed: some checks were skipped, so the score may be too high.
        </p>
      )}
    </>
  )
}
