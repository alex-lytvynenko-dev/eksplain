export function ClusterUnreadable({ error }: { error: string | null }) {
  return (
    <div
      data-testid="cluster-unreadable"
      role="alert"
      className="rounded-lg border border-red-300 bg-red-50 p-4 text-sm text-red-800 dark:border-red-800 dark:bg-red-950 dark:text-red-200"
    >
      <h2 className="text-base font-semibold">Cannot read the cluster</h2>
      <p className="mt-1">
        The last scan failed, so there is no health score or findings to show. This does not mean the
        cluster is healthy.
      </p>
      <ul className="mt-2 list-disc pl-5">
        <li>
          Running on your machine: check that <code>kubectl get nodes</code> works with the same
          <code> KUBECONFIG</code>.
        </li>
        <li>
          Running in the cluster: check the pod logs and that Eksplain&apos;s ServiceAccount still has
          its ClusterRole.
        </li>
      </ul>
      {error && (
        <details className="mt-2">
          <summary className="cursor-pointer">Error details</summary>
          <pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap break-all text-xs">
            {error}
          </pre>
        </details>
      )}
    </div>
  )
}
