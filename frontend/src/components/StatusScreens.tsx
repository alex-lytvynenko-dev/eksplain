import type { ReactNode } from 'react'

import { useCluster } from '../api/queries'
import { Lighthouse } from './Brand'
import { Steps } from './Steps'

/** Nothing can be shown: say so, never anything that could read as a healthy cluster. */
function ClusterUnreadable({ error }: { error: string | null }) {
  return (
    <div className="stack" data-testid="cluster-unreadable" role="alert">
      <div className="frame">
        <div className="hero notice">
          <div className="notice-text">
            <h2>Cannot read the cluster</h2>
            <p>
              The last scan failed, so there is no health score and no list of problems. This does
              not mean that the cluster is healthy.
            </p>
            {error && (
              <details>
                <summary>Error details</summary>
                <pre tabIndex={0}>{error}</pre>
              </details>
            )}
          </div>
          <div className="quay">
            <Lighthouse beam={false} />
          </div>
        </div>
      </div>
      <section className="panel padded">
        <h2>Try these in order</h2>
        <Steps
          steps={[
            {
              text: 'Check that the cluster answers. If Eksplain runs on your computer, use the same `KUBECONFIG`.',
              command: 'kubectl get nodes',
            },
            {
              text: 'If Eksplain runs with `docker run`, read its log. For a cluster on this computer, see “Local clusters” in the README.',
              command: 'docker logs eksplain',
            },
            {
              text: 'If Eksplain runs in the cluster, read its log.',
              command: 'kubectl logs -n eksplain deployment/eksplain --tail=50',
            },
            {
              text: 'Check that its service account may still read pods. The answer should be “yes”.',
              command:
                'kubectl auth can-i list pods --all-namespaces --as=system:serviceaccount:eksplain:eksplain',
            },
          ]}
        />
      </section>
    </div>
  )
}

function Notice({ title, text, beam }: { title: string; text: string; beam: boolean }) {
  return (
    <div className={beam ? 'frame scanning' : 'frame'} role="status">
      <div className="hero notice">
        <div className="notice-text">
          <h2>{title}</h2>
          <p>{text}</p>
        </div>
        <div className="quay">
          <Lighthouse beam={beam} />
        </div>
      </div>
    </div>
  )
}

/** Shows its children only when the last scan could read the cluster, else says why not. */
export function ClusterGate({ children }: { children: ReactNode }) {
  const { data: cluster, isError } = useCluster()
  if (isError) {
    return (
      <Notice
        title="Eksplain is not answering"
        text="This page cannot reach the Eksplain server. It keeps trying, and fills in by itself when the server is back."
        beam={false}
      />
    )
  }
  if (!cluster) return <p className="muted">Loading…</p>
  if (cluster.cluster_readable === null) {
    return (
      <Notice
        title="First scan in progress"
        text="Eksplain is reading the cluster and running its checks. The health score and any problems appear here as soon as it finishes."
        beam
      />
    )
  }
  if (!cluster.cluster_readable) return <ClusterUnreadable error={cluster.cluster_error} />
  return children
}
