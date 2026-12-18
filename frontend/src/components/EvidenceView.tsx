// Renders a Finding's `evidence` dict[str, Any] as a readable key-value block.
// Evidence shape varies per check (see docs/checks.md) — this makes no assumption
// about fixed keys and handles primitives, multiline strings (e.g. log_excerpt),
// arrays, and nested objects reasonably.
function EvidenceValue({ value }: { value: unknown }) {
  if (value === null || value === undefined) {
    return <span className="italic text-slate-400">null</span>
  }

  if (typeof value === 'string') {
    if (value.includes('\n')) {
      return (
        <pre className="max-h-64 overflow-auto rounded-md bg-slate-900 p-3 text-xs text-slate-100 dark:bg-black">
          {value}
        </pre>
      )
    }
    return <span>{value}</span>
  }

  if (typeof value === 'number' || typeof value === 'boolean') {
    return <span>{String(value)}</span>
  }

  if (Array.isArray(value)) {
    if (value.length === 0) {
      return <span className="italic text-slate-400">(empty list)</span>
    }
    return (
      <ul className="flex flex-col gap-1">
        {value.map((item, index) => (
          // eslint-disable-next-line react/no-array-index-key -- evidence arrays have no stable id
          <li key={index} className="rounded bg-slate-50 px-2 py-1 dark:bg-slate-800">
            <EvidenceValue value={item} />
          </li>
        ))}
      </ul>
    )
  }

  if (typeof value === 'object') {
    return (
      <div className="flex flex-col gap-1 rounded-md border border-slate-200 p-2 dark:border-slate-700">
        {Object.entries(value as Record<string, unknown>).map(([k, v]) => (
          <div key={k} className="flex gap-2 text-sm">
            <span className="shrink-0 font-medium text-slate-500 dark:text-slate-400">{k}:</span>
            <div className="min-w-0 flex-1">
              <EvidenceValue value={v} />
            </div>
          </div>
        ))}
      </div>
    )
  }

  return <span>{String(value)}</span>
}

export function EvidenceView({ evidence }: { evidence: Record<string, unknown> }) {
  const entries = Object.entries(evidence)
  if (entries.length === 0) {
    return <div className="text-sm italic text-slate-400">No evidence recorded.</div>
  }
  return (
    <dl className="flex flex-col gap-3" data-testid="evidence-block">
      {entries.map(([key, value]) => (
        <div key={key}>
          <dt className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
            {key}
          </dt>
          <dd>
            <EvidenceValue value={value} />
          </dd>
        </div>
      ))}
    </dl>
  )
}
