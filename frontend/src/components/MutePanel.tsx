import { useMutation, useQueryClient } from '@tanstack/react-query'
import type { FormEvent } from 'react'
import { useState } from 'react'

import { deleteMute, muteFinding } from '../api/client'
import type { MuteScope } from '../api/types'
import { checkName } from '../lib/areas'
import type { Problem } from '../lib/problems'
import { plural } from '../lib/text'
import { dateTime } from '../lib/time'

const PERIODS = [
  { label: '1 day', hours: 24 },
  { label: '1 week', hours: 24 * 7 },
  { label: '1 month', hours: 24 * 30 },
  { label: 'Until I unmute it', hours: undefined },
]

// A mute changes the score, the lists and the checks.
function useRefreshing<T>(change: (value: T) => Promise<void>, done?: () => void) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: change,
    onSuccess: done,
    // Also after an error: some of several findings may have been muted.
    onSettled: () => queryClient.invalidateQueries(),
  })
}

export function MutePanel({ problem, onDone }: { problem: Problem; onDone: () => void }) {
  const first = problem.findings[0]
  const { namespace, kind } = first.resource
  const check = `“${checkName(first.check_id, first.title)}”`
  const scopes: { scope: MuteScope; label: string }[] = [
    {
      scope: 'finding',
      label:
        problem.findings.length === 1 ? 'Only this' : `Only these ${problem.findings.length} objects`,
    },
    ...(namespace ? [{ scope: 'namespace' as const, label: `${check} in ${namespace}` }] : []),
    { scope: 'check', label: `${check} in the whole cluster` },
  ]
  const [scope, setScope] = useState<MuteScope>('finding')
  const [period, setPeriod] = useState(1)
  const [reason, setReason] = useState('')

  const mute = useRefreshing(async () => {
    const body = { scope, reason: reason.trim() || undefined, hours: PERIODS[period].hours }
    // Wider scopes cover every finding at once, but a group can span namespaces.
    const seen = new Set<string>()
    for (const finding of problem.findings) {
      const key = { finding: finding.id, namespace: String(finding.resource.namespace), check: '' }[scope]
      if (seen.has(key)) continue
      seen.add(key)
      await muteFinding(finding.id, body)
    }
  }, onDone)

  const submit = (e: FormEvent) => {
    e.preventDefault()
    mute.mutate(undefined)
  }

  return (
    <form className="mute" onSubmit={submit} data-testid="mute-form">
      <fieldset>
        <legend>What to mute</legend>
        {scopes.map((s) => (
          <label key={s.scope}>
            <input
              type="radio"
              name="scope"
              checked={scope === s.scope}
              onChange={() => setScope(s.scope)}
            />
            {s.label}
          </label>
        ))}
        {kind === 'Pod' && scope === 'finding' && (
          <p className="muted">
            A replaced pod gets a new name, so the problem comes back with it. Mute it in the
            namespace to keep it away.
          </p>
        )}
      </fieldset>
      <div className="mute-fields">
        <label>
          For how long
          <select value={period} onChange={(e) => setPeriod(Number(e.target.value))}>
            {PERIODS.map((p, i) => (
              <option key={p.label} value={i}>
                {p.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Reason (optional)
          <input value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)} />
        </label>
      </div>
      {mute.isError && <p role="alert">This could not be muted. Try again.</p>}
      <div className="actions">
        <button type="submit" className="button" disabled={mute.isPending}>
          Mute
        </button>
        <button type="button" className="chip" onClick={onDone}>
          Cancel
        </button>
      </div>
    </form>
  )
}

export function MutedNote({ problem }: { problem: Problem }) {
  const mutes = new Map(problem.findings.flatMap((f) => (f.mute ? [[f.mute.id, f.mute]] : [])))
  const first = [...mutes.values()][0]
  const unmute = useRefreshing(async () => {
    for (const id of mutes.keys()) await deleteMute(id)
  })
  if (!first) return null
  const wider = [...mutes.values()].find((m) => m.scope !== 'finding')
  return (
    <div className="note" data-testid="muted-note">
      <p>
        {first.expires_at ? `Muted until ${dateTime(first.expires_at)}.` : 'Muted until you unmute it.'}
        {first.reason && ` Reason: ${first.reason}`}
        {wider &&
          ` This mute covers the check in the whole ${wider.scope === 'check' ? 'cluster' : 'namespace'}, so unmuting brings back all of it.`}
      </p>
      <button
        type="button"
        className="chip"
        disabled={unmute.isPending}
        onClick={() => unmute.mutate(undefined)}
      >
        Unmute{mutes.size > 1 && ` (${plural(mutes.size, 'mute')})`}
      </button>
      {unmute.isError && <p role="alert">This could not be unmuted. Try again.</p>}
    </div>
  )
}
