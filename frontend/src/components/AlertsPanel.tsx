import { useMutation, useQueryClient } from '@tanstack/react-query'

import { sendTestAlert } from '../api/client'
import { useAlerts } from '../api/queries'
import { SEVERITY_NAME } from '../lib/severity'
import { relativeTime } from '../lib/time'

const GUIDE = 'https://github.com/alex-lytvynenko-dev/eksplain/blob/main/docs/dashboard.md#alerts'

/** Whether new problems are sent anywhere, so that nobody has to keep the page open. */
export function AlertsPanel() {
  const queryClient = useQueryClient()
  const alerts = useAlerts().data
  const test = useMutation({
    mutationFn: sendTestAlert,
    onSuccess: (status) => queryClient.setQueryData(['alerts'], status),
  })
  if (!alerts) return null
  if (!alerts.configured) {
    return (
      <section className="panel padded" data-testid="alerts">
        <h2>Alerts are off</h2>
        <p className="muted">
          Eksplain can send new problems to Slack or any webhook.{' '}
          <a href={GUIDE} target="_blank" rel="noreferrer">
            How to turn it on
          </a>
        </p>
      </section>
    )
  }
  const level = SEVERITY_NAME[alerts.min_severity].toLowerCase()
  return (
    <section className="panel padded spread" data-testid="alerts">
      <div>
        <h2>Alerts are on</h2>
        <p className="muted">
          New problems rated {level} or worse are sent to your webhook.{' '}
          {alerts.last_sent_at
            ? `Last message: ${relativeTime(alerts.last_sent_at)}.`
            : 'Nothing has been sent yet.'}
        </p>
        {alerts.last_error && (
          <p className="high">The last message did not arrive: {alerts.last_error}</p>
        )}
        {test.isError && <p role="alert">The test could not be sent. Try again.</p>}
      </div>
      <button
        type="button"
        className="chip"
        disabled={test.isPending}
        onClick={() => test.mutate()}
      >
        {test.isPending ? 'Sending…' : test.isSuccess ? 'Send another test' : 'Send a test'}
      </button>
    </section>
  )
}
