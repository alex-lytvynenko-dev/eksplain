import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'

import { postScan } from '../api/client'
import { useChecks, useCluster, useHealth, useScanStatus } from '../api/queries'
import { plural } from '../lib/text'
import { relativeTime } from '../lib/time'
import { Mark } from './Mark'

// Re-renders so that "12 sec ago" stays true.
function useTick(ms: number) {
  const [, tick] = useState(0)
  useEffect(() => {
    const timer = setInterval(() => tick((n) => n + 1), ms)
    return () => clearInterval(timer)
  }, [ms])
}

function useConnections() {
  const cluster = useCluster().data
  const health = useHealth().data
  const awsOff = useChecks().data?.some((c) => c.reason === 'aws_off')
  if (!cluster || cluster.cluster_readable === null) return null
  const aws = awsOff
    ? ({ kind: 'none', text: 'AWS not set up' } as const)
    : health?.aws_reachable
      ? ({ kind: 'ok', text: 'AWS connected' } as const)
      : ({ kind: 'high', text: 'AWS not answering' } as const)
  const kubernetes = cluster.cluster_readable
    ? ({ kind: 'ok', text: 'Kubernetes connected' } as const)
    : ({ kind: 'critical', text: 'Kubernetes not answering' } as const)
  return [kubernetes, aws]
}

export function TopBar() {
  useTick(5000)
  const queryClient = useQueryClient()
  const cluster = useCluster().data
  const connections = useConnections()
  const status = useScanStatus().data
  const scan = useMutation({
    mutationFn: postScan,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['scanStatus'] }),
  })
  const scanning = status?.state === 'running' || scan.isPending

  const facts = cluster?.cluster_readable
    ? [
        cluster.k8s_version && `Kubernetes ${cluster.k8s_version.replace(/^v|-eks-.*/g, '')}`,
        plural(cluster.node_count, 'node'),
        plural(cluster.pod_count, 'pod'),
      ]
    : []

  return (
    <div className="top">
      <div className="cluster">
        <h1>{cluster?.eks_cluster_name ?? 'Kubernetes cluster'}</h1>
        <span className="muted">{facts.filter(Boolean).join(' · ')}</span>
      </div>
      <div className="connections">
        {connections?.map((c) => (
          <span key={c.text} className={c.kind}>
            <Mark kind={c.kind} />
            {c.text}
          </span>
        ))}
        <span data-testid="last-scan-time" data-last-scan-iso={cluster?.last_scan_at ?? ''}>
          {scan.isError
            ? 'The scan could not start'
            : cluster?.last_scan_at
              ? `Scanned ${relativeTime(cluster.last_scan_at)}`
              : ''}
        </span>
      </div>
      <button
        type="button"
        className="button"
        data-testid="scan-now-button"
        disabled={scanning}
        onClick={() => scan.mutate()}
      >
        {scanning ? 'Scanning…' : cluster?.cluster_readable === false ? 'Try again' : 'Scan now'}
      </button>
    </div>
  )
}
