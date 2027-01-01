import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'

import type { ClusterMap, MapNode, MapPod, Severity } from '../api/types'
import { SEVERITY_ORDER } from '../api/types'
import type { Problem } from '../lib/problems'
import { plural, shortNode } from '../lib/text'
import { Lighthouse } from './Brand'

const SHOWN_NODES = 4
const MAX_ROWS = 6
const CONTAINER = 24 // width of a container and its gap

const rank = (severity: Severity | undefined) =>
  severity ? SEVERITY_ORDER.indexOf(severity) : SEVERITY_ORDER.length

/** Which problem to show for a pod or a node. The worst one wins. */
function useProblemIndex(problems: Problem[]) {
  return useMemo(() => {
    const index = new Map<string, Problem>()
    for (const problem of problems) {
      for (const { resource } of problem.findings) {
        const key = [resource.kind, resource.namespace, resource.name].join('|')
        // Problems are sorted worst first.
        if (!index.has(key)) index.set(key, problem)
      }
    }
    const find = (...key: (string | null)[]) => index.get(key.join('|'))
    return {
      ofPod: (p: MapPod) => {
        const own = find('Pod', p.namespace, p.name)
        const workload = find(p.workload_kind, p.namespace, p.workload)
        return rank(workload?.severity) < rank(own?.severity) ? workload : own
      },
      ofNode: (n: MapNode) => find('Node', null, n.name),
    }
  }, [problems])
}

function Container({ pod, problem, onPoint }: { pod: MapPod; problem?: Problem; onPoint: (text: string) => void }) {
  const text = `${pod.namespace}/${pod.name}: ${problem ? problem.title : 'no known problem'}`
  const point = () => onPoint(text)
  if (!problem) return <span className="container" title={text} onMouseEnter={point} />
  return (
    <Link
      to={`/findings/${problem.id}`}
      className={`container lit ${problem.severity}`}
      title={text}
      aria-label={text}
      onMouseEnter={point}
      onFocus={point}
    />
  )
}

/** The README's sea, in the same width as the ship on it. */
function Waves({ width }: { width: number }) {
  const circles = []
  for (const [y, shift] of [
    [26, 0],
    [36, 20],
  ]) {
    for (let x = shift - 40; x <= width + 40; x += 40) {
      for (const r of [20, 13, 6]) {
        circles.push(<circle key={`${x}-${y}-${r}`} cx={x} cy={y} r={r} className={r === 20 ? 'water' : undefined} />)
      }
    }
  }
  return (
    <svg className="waves" viewBox={`0 0 ${width} 26`} width={width} height={26} aria-hidden="true">
      {circles}
    </svg>
  )
}

/** What the hull's colour means, in two or three words. */
function trouble(node: MapNode, problem: Problem) {
  if (!node.ready) return 'not ready'
  if (node.pressures.length) return 'under pressure'
  return problem.findings[0].check_id === 'eks.nodegroup' ? 'unknown node group' : 'needs a look'
}

function Ship({ node, width, index, onPoint }: { node: MapNode; width: number; index: ReturnType<typeof useProblemIndex>; onPoint: (text: string) => void }) {
  const problem = index.ofNode(node)
  const columns = Math.floor((width - 40) / CONTAINER)
  // On a crowded node the pods with problems must stay visible.
  const pods = node.pods.map((pod) => ({ pod, problem: index.ofPod(pod) }))
  const capacity = columns * MAX_ROWS
  const loaded =
    pods.length <= capacity
      ? pods
      : pods.toSorted((a, b) => rank(a.problem?.severity) - rank(b.problem?.severity)).slice(0, capacity)
  const hidden = pods.length - loaded.length
  const note = plural(pods.length, 'pod') + (hidden ? `, ${loaded.length} drawn` : '')
  const name = shortNode(node.name)

  return (
    <div className="ship" style={{ width }}>
      <div className="cargo" style={{ width: columns * CONTAINER }}>
        {loaded.map((p) => (
          <Container key={`${p.pod.namespace}/${p.pod.name}`} {...p} onPoint={onPoint} />
        ))}
      </div>
      <svg className="hull" viewBox={`0 0 ${width} 44`} width={width} height="44" aria-hidden="true">
        <path fill="#F9EFD8" d="M8 2V-34H28V2Z" />
        <path fill="#D14B30" d="M13 -34V-46H23V-34Z" />
        <path stroke="#12233F" strokeWidth="4" strokeDasharray="4 3" d="M11 -25H26M11 -14H26" />
        <path fill="#F9EFD8" d={`M0 2H${width - 2}L${width - 8} 11H3Z`} />
        <path fill="#D9A441" d={`M3 11H${width - 8}L${width - 10} 15H4Z`} />
        <path className={problem?.severity ?? 'sound'} d={`M4 15H${width - 10}L${width - 26} 44H12Z`} />
      </svg>
      <Waves width={width} />
      <div className="ship-label">
        <span className="node-name" title={node.name}>
          {name}
        </span>
        {problem ? (
          <Link to={`/findings/${problem.id}`} className={problem.severity} aria-label={problem.title}>
            {note}, {trouble(node, problem)}
          </Link>
        ) : (
          <span className="muted">{note}</span>
        )}
      </div>
    </div>
  )
}

export function Fleet({ map, problems }: { map: ClusterMap; problems: Problem[] }) {
  const [pointed, setPointed] = useState('')
  const [all, setAll] = useState(false)
  const index = useProblemIndex(problems)

  const worst = (n: MapNode) =>
    Math.min(rank(index.ofNode(n)?.severity), ...n.pods.map((p) => rank(index.ofPod(p)?.severity)))
  // Keep the cluster's own order while everything fits, else bring the troubled nodes forward.
  const nodes =
    map.nodes.length <= SHOWN_NODES ? map.nodes : map.nodes.toSorted((a, b) => worst(a) - worst(b))
  const shown = all ? nodes : nodes.slice(0, SHOWN_NODES)
  const width = nodes.length === 1 ? 480 : nodes.length === 2 ? 320 : 160

  const waiting = map.waiting.map((pod) => ({ pod, problem: index.ofPod(pod) }))
  const firstWaiting = waiting.find((w) => w.problem)?.problem
  const waitingText = `${plural(waiting.length, 'pod')} waiting for a node`
  const hint =
    'Each ship is a node and each container a pod.' +
    (problems.length ? ' Select a lit one to see its problem.' : '')

  return (
    <>
      <div className="fleet">
        {shown.map((node) => (
          <Ship key={node.name} node={node} width={width} index={index} onPoint={setPointed} />
        ))}
        {waiting.length > 0 && (
          <p className="waiting-line">
            {firstWaiting ? <Link to={`/findings/${firstWaiting.id}`}>{waitingText}</Link> : waitingText}
          </p>
        )}
        <p className="hint">{pointed || hint}</p>
        {nodes.length > SHOWN_NODES && (
          <button type="button" className="link" onClick={() => setAll(!all)}>
            {all ? 'Show fewer nodes' : `Show all ${nodes.length} nodes`}
          </button>
        )}
      </div>
      <div className="quay">
        <Lighthouse />
        <div className="quay-label">
          {waiting.length > 0 && (
            <>
              <div className="quay-cargo">
                {waiting.slice(0, 4).map((w) => (
                  <Container key={`${w.pod.namespace}/${w.pod.name}`} {...w} onPoint={setPointed} />
                ))}
              </div>
              {waitingText}
            </>
          )}
        </div>
      </div>
    </>
  )
}
