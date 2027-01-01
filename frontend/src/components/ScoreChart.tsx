import type { KeyboardEvent, PointerEvent } from 'react'
import { useEffect, useRef, useState } from 'react'

import type { HistoryPoint } from '../api/types'
import { dateTime } from '../lib/time'

const HEIGHT = 240
const EDGE = { top: 14, right: 18, bottom: 30, left: 40 }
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

const tick = (ms: number, days: boolean) =>
  new Date(ms).toLocaleString(
    undefined,
    days ? { month: 'short', day: 'numeric' } : { hour: '2-digit', minute: '2-digit' },
  )

/** The health score over time. A scan that could not read the cluster leaves a gap. */
export function ScoreChart({ points, hours }: { points: HistoryPoint[]; hours: number }) {
  const [ref, width] = useWidth()
  const [active, setActive] = useState<number | null>(null)

  const times = points.map((p) => Date.parse(p.at))
  const start = times[0]
  const span = Math.max(times[times.length - 1] - start, 1)
  const x = (ms: number) =>
    EDGE.left + ((ms - start) / span) * Math.max(width - EDGE.left - EDGE.right, 0)
  const y = (score: number) =>
    EDGE.top + (1 - score / 100) * (HEIGHT - EDGE.top - EDGE.bottom)

  // The score holds until the next scan, so draw steps and not slopes.
  let path = ''
  points.forEach(({ health_score }, i) => {
    if (health_score === null) return
    const joined = i > 0 && points[i - 1].health_score !== null
    path += `${joined ? 'H' : 'M'}${x(times[i])}${joined ? 'V' : ' '}${y(health_score)}`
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
  const last = points[points.length - 1]

  return (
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
          {ticks.map((part) => (
            <text
              key={part}
              x={x(start + part * span)}
              y={HEIGHT - 8}
              textAnchor={part === 0 ? 'start' : part === 1 ? 'end' : 'middle'}
            >
              {tick(start + part * span, hours > 48 && span > 48 * 3_600_000)}
            </text>
          ))}
          <path className="line" d={path} />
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
            <span className="muted">{dateTime(point.at)}</span>
          </>
        )}
      </div>
    </div>
  )
}
