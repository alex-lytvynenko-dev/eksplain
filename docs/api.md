# REST API

The eksplain backend is a JSON API under `/api`. There is no authentication. In development the server listens on port 8000. A cluster install serves the same API on the Helm service, port 8000 (NodePort 30080 in the mock lab).

Interactive OpenAPI is at `/docs`. The machine-readable schema is at `/openapi.json`.

Timestamps are ISO 8601 strings in UTC. A query value that is not one of the documented enums, or a `limit` / `offset` outside its range, returns `422`.

A background loop runs a scan about every `EKSPLAIN_SCAN_INTERVAL_SECONDS` seconds (default 60). `POST /api/scan` starts one immediately. Each finished scan replaces the previous findings, and is recorded in the history.

## History storage

History and mutes are kept in SQLite at `EKSPLAIN_DB_PATH` (default `~/.eksplain/history.db`; `:memory:` keeps them only until the process stops). If the file cannot be used, they are kept in memory and `GET /api/health` reports `history_persistent: false`. Resolved findings and scan summaries are dropped after `EKSPLAIN_HISTORY_RETENTION_DAYS` days (default 30).

A scan that cannot read the cluster is not recorded, so nothing is marked as resolved by it. The same applies to the `eks.*` findings when AWS could not be read, and to a check that crashed.

## Alerts

Set `EKSPLAIN_ALERT_WEBHOOK_URL` to have new findings POSTed to a webhook. A Slack incoming webhook works as it is. Treat the URL as a secret.

| Variable | Default | Meaning |
|---|---|---|
| `EKSPLAIN_ALERT_WEBHOOK_URL` | empty (off) | Where to POST |
| `EKSPLAIN_ALERT_MIN_SEVERITY` | `high` | The least severe finding to send |
| `EKSPLAIN_ALERT_DELAY_SECONDS` | `120` | How long a fault must last first |
| `EKSPLAIN_PUBLIC_URL` | empty | The dashboard's address, added to the message |

One message lists everything that became due after a scan, one line per problem, titled as on the screens. A problem is sent once, however its pods are replaced, and one that goes away and comes back is not sent again for six hours. Muted findings are not sent. What the very first scan finds is not sent. A failed delivery is retried after the next scan, for up to an hour. Redirects are not followed.

```json
{
  "text": "Eksplain found 1 new problem in shop-prod:\n• [high] cart keeps crashing (shop, 2 pods)",
  "cluster": "shop-prod",
  "problems": [{ "title": "cart keeps crashing", "severity": "high", "check_id": "pod.crashloop", "finding_ids": ["0123456789abcdef", "fedcba9876543210"] }],
  "findings": [{ "id": "0123456789abcdef", "check_id": "pod.crashloop", "title": "Pod in CrashLoopBackOff", "severity": "high", "resource": { "kind": "Pod", "namespace": "shop", "name": "cart-7d9f", "uid": null }, "probable_cause": "..." }]
}
```

## Shared types

### Severity

`critical`, `high`, `medium`, `low`, `info`

### Category

`workload`, `scheduling`, `storage`, `networking`, `node`, `eks_control_plane`, `eks_networking`, `eks_auth`, `eks_addons`

### Resource

```json
{
  "kind": "Pod",
  "namespace": "default",
  "name": "flaky-app-abc123",
  "uid": "a1b2c3d4-e5f6-7890-abcd-ef1234567890"
}
```

`namespace` and `uid` are `null` when the resource has none. Cluster-scoped resources such as nodes omit the namespace.

### Finding

```json
{
  "id": "0123456789abcdef",
  "check_id": "pod.crashloop",
  "title": "Pod in CrashLoopBackOff",
  "severity": "high",
  "category": "workload",
  "resource": { "kind": "Pod", "namespace": "default", "name": "flaky-app-abc123", "uid": null },
  "evidence": { "container": "app", "restart_count": 7 },
  "probable_cause": "Container 'app' is repeatedly crashing.",
  "remediation": "Inspect the log excerpt and the last exit code.",
  "docs_link": "docs/checks.md#podcrashloop",
  "timestamp": "2026-12-18T15:04:05.123456Z"
}
```

`id` is 16 hex characters, stable for the same check and resource across scans. `evidence` keys depend on the check. See [checks.md](checks.md).

## GET /api/health

Process status. The Helm probes call this endpoint.

`200` while Kubernetes collection has succeeded, or has failed fewer than `EKSPLAIN_K8S_UNREACHABLE_THRESHOLD` times in a row (default 2).

`503` once that threshold is reached. An AWS outage does not change the status code.

```json
{
  "status": "ok",
  "version": "0.1.0",
  "last_scan_at": "2026-12-18T15:04:05.123456Z",
  "k8s_reachable": true,
  "aws_reachable": true,
  "history_persistent": true
}
```

`status` is `ok` or `unreachable`. `version` is `EKSPLAIN_VERSION` (default `0.1.0`). `last_scan_at` is `null` before the first finished scan. `k8s_reachable` and `aws_reachable` reflect the latest collection attempt.

## GET /api/cluster

Counts and versions from the latest snapshots, plus a health score over the current findings.

```json
{
  "node_count": 2,
  "pod_count": 14,
  "k8s_version": "v1.31.4+k3s1",
  "eks_cluster_name": "demo",
  "eks_cluster_version": "1.31",
  "health_score": 72,
  "muted_count": 0,
  "cluster_readable": true,
  "cluster_error": null,
  "last_scan_at": "2026-12-18T15:04:05.123456Z"
}
```

Before a successful collection, counts are `0` and the version fields are `null`.

`cluster_readable` is `true` or `false` for the last finished scan, and `null` before the first one. `cluster_error` holds that scan's collection error. `health_score` is `null` unless `cluster_readable` is `true`, so an unread cluster is never scored as healthy. Otherwise it is an integer from 1 to 100:

```
score = round(100 * 75 / (75 + penalty))
```

`penalty` adds 25, 10, 3 or 1 for each critical, high, medium or low problem. Findings with the same `problem` value count once (see [checks.md](checks.md)).

`info` findings and muted findings do not change the score. `muted_count` is the number of muted findings in the latest scan.

## GET /api/findings

The latest findings. Filters are combined with AND. `total` is the filtered count, before paging.

| Query | Default | Meaning |
|---|---|---|
| `severity` | none | One severity value |
| `category` | none | One category value |
| `namespace` | none | Exact `resource.namespace` |
| `check_id` | none | Exact check id, such as `pod.crashloop` |
| `q` | none | Text in the title, cause, check id or resource, ignoring case |
| `muted` | `false` | `false` hides muted findings, `true` shows only them, `all` shows both |
| `sort` | `severity` | `severity` (worst first, then newest) or `first_seen` (newest first) |
| `limit` | `100` | Page size, from 1 to 1000 |
| `offset` | `0` | Number of filtered findings to skip |

```json
{
  "items": [],
  "total": 0
}
```

`items` is an array of findings, each with three history fields:

```json
{
  "first_seen": "2026-12-18T09:00:00.000000Z",
  "resolved_at": null,
  "mute": null
}
```

`problem` names what there is to fix: findings that share it are one problem. `first_seen` is when that problem appeared, so a replaced pod keeps it. A problem that goes away and comes back within 10 minutes carries on; later it starts again. `resolved_at` is `null` while the finding is open. `mute` is `null`, or the mute that hides it (see `GET /api/mutes`).

## GET /api/findings/{id}

One finding, with the history fields. A finding that is no longer reported is still returned, with `resolved_at` set, until the retention period ends.

`404` with body `{"detail": "finding not found"}` when the id is unknown.

## POST /api/findings/{id}/mute

Mute a finding. The body is JSON (`Content-Type: application/json`); every field is optional.

```json
{ "scope": "finding", "reason": "known, fix planned", "hours": 24 }
```

| `scope` | Hides |
|---|---|
| `finding` (default) | This check on this resource |
| `namespace` | This check on any resource in the finding's namespace |
| `check` | This check everywhere |

Without `hours` the mute does not expire. A pod's name changes when it is replaced, so use `namespace` or `check` to keep such a fault muted. Muting the same thing again replaces the mute. The response is `201` with the mute.

## GET /api/mutes

The mutes in force, oldest first.

```json
[
  {
    "id": "5d0c6f2a9b9e4f0f8a1c3e7d2b4a6c8e",
    "scope": "namespace",
    "check_id": "pod.crashloop",
    "namespace": "default",
    "finding_id": null,
    "title": "Pod in CrashLoopBackOff",
    "reason": "known, fix planned",
    "created_at": "2026-12-18T15:04:05.123456Z",
    "expires_at": null,
    "matching": 3
  }
]
```

`matching` is how many findings of the latest scan the mute covers.

## DELETE /api/mutes/{id}

Remove a mute. `204`, or `404` when there is no such mute.

## GET /api/changes

What appeared and what was resolved, worst first. Muted findings are left out. Both are about problems: `new` holds the findings of problems that did not exist before, and `resolved` those of problems that have no finding left. A replaced pod is in neither.

| Query | Default | Meaning |
|---|---|---|
| `hours` | none | Changes in the last N hours |
| `since` | the previous recorded scan | Changes after this ISO 8601 time. Wins over `hours` |

```json
{ "since": "2026-12-18T15:03:05Z", "until": "2026-12-18T15:04:08Z", "new": [], "resolved": [] }
```

`new` and `resolved` are arrays of findings with the history fields. What the very first scan found is not listed as new. `since` is `null` until two scans have been recorded.

## GET /api/history

Score and counts over time, for the last `hours` hours (default 24), oldest first. At most 200 points are returned; a longer series is thinned, and each point then sums the `new` and `resolved` of the scans it stands for.

```json
{
  "points": [
    { "at": "2026-12-18T15:04:08Z", "health_score": 72, "critical": 0, "high": 2, "medium": 2, "low": 2, "info": 0, "new": 1, "resolved": 0, "aws_skipped": false, "failed_checks": 0 }
  ]
}
```

`aws_skipped` is `true` when AWS did not answer, and `failed_checks` counts checks that crashed. Either way the score lacks those checks, so it can be higher than it should.

## GET /api/alerts

Whether new findings are sent to a webhook, and how the last attempt went. The URL is never returned.

```json
{ "configured": true, "min_severity": "high", "delay_seconds": 120, "last_sent_at": null, "last_error": null }
```

## POST /api/alerts/test

Send a test message. The body is `{}` with `Content-Type: application/json`. Returns the same object as `GET /api/alerts`; `last_error` is `null` when the message arrived. `409` when no webhook is set.

## GET /api/export

The report for scripts, with one entry per finding in the checks' own words. The dashboard builds its HTML, Markdown and CSV downloads itself, with the problems and wording of its screens, and uses this endpoint for JSON.

Download the latest findings as a report. `format` is `html` (default, printable), `md`, `csv` or `json`. Muted findings are listed separately, and marked in the CSV. A report made while the cluster cannot be read says so.

## POST /api/scan

Start a scan. The response is `202` and does not wait for collectors or checks.

```json
{
  "scan_id": "3f1c0a2e-7b64-4d1a-9e2f-0c8a6b5d4e31",
  "started_at": "2026-12-18T15:04:05.123456Z"
}
```

If a scan is already running, the response is still `202` and returns that scan. A second scan is not started.

`scan_id` is a UUID. Watch `GET /api/scan/status` or `GET /api/events` for completion.

## GET /api/scan/status

```json
{
  "state": "idle",
  "scan_id": "3f1c0a2e-7b64-4d1a-9e2f-0c8a6b5d4e31",
  "started_at": "2026-12-18T15:04:05.123456Z",
  "finished_at": "2026-12-18T15:04:08.123456Z",
  "duration_s": 3.0,
  "findings_count": 4,
  "error": null
}
```

`state` is `idle` or `running`. Before the first scan, `scan_id`, `started_at`, and `finished_at` are `null`, `duration_s` is `null`, and `findings_count` is `0`.

`error` is `null`, or `k8s collection failed: ...` when the Kubernetes collector raised. An AWS collection failure is not copied into `error`. Findings from a scan that could not read the cluster are empty, except an info finding when AWS collection is enabled and returned nothing.

## GET /api/checks

The registered checks and how each one went in the latest scan. `description` is the same string as `title`.

`result` is one of:

| `result` | Meaning |
|---|---|
| `passed` | The check ran and found nothing. |
| `problems` | It found something. `findings_count` says how much, muted findings included. |
| `partial` | Only its Kubernetes half ran, because AWS gave no data. |
| `skipped` | It needs AWS, which gave no data. |
| `failed` | It stopped with an error, so its result is unknown. |
| `not_run` | There is no scan yet, or the cluster could not be read. |

`reason` explains the last four: `aws_off`, `aws_unreachable`, `error` or `cluster_unreadable`. Otherwise it is `null`.

```json
[
  {
    "id": "pod.crashloop",
    "title": "Pod in CrashLoopBackOff",
    "category": "workload",
    "description": "Pod in CrashLoopBackOff",
    "result": "problems",
    "reason": null,
    "findings_count": 2
  }
]
```

## GET /api/map

Which pod runs where, for the picture on the Overview page. Finished pods are left out. `waiting` holds the pods without a node. Both lists are empty while the cluster cannot be read.

```json
{
  "nodes": [
    {
      "name": "ip-10-0-1-12.eu-west-1.compute.internal",
      "ready": true,
      "pressures": ["DiskPressure"],
      "pods": [
        {
          "name": "checkout-api-6f8b7c9d5-x2rn4",
          "namespace": "shop",
          "workload": "checkout-api",
          "workload_kind": "Deployment",
          "phase": "Running"
        }
      ]
    }
  ],
  "waiting": []
}
```

## GET /api/events

Server-sent events. The response content type is `text/event-stream`. The stream stays open and sends an event when a scan starts and when it finishes. A client that connects mid-scan does not receive the events it missed.

Each message has an `event` name and a JSON `data` payload.

`scan_started`

```json
{ "scan_id": "3f1c0a2e-7b64-4d1a-9e2f-0c8a6b5d4e31", "started_at": "2026-12-18T15:04:05.123456Z" }
```

Sent only when this call starts a new scan. A `POST /api/scan` that joins a scan already in progress does not emit another `scan_started`.

`scan_finished`

```json
{
  "scan_id": "3f1c0a2e-7b64-4d1a-9e2f-0c8a6b5d4e31",
  "finished_at": "2026-12-18T15:04:08.123456Z",
  "duration_s": 3.0,
  "findings_count": 4
}
```

`finding_update`

```json
{ "findings_count": 4 }
```

Sent immediately after `scan_finished`, and when a mute is added or removed. The payload is the count, not the finding objects. Read `GET /api/findings` for the records.

## CORS

Browser calls from another origin are allowed for the origins in `EKSPLAIN_CORS_ORIGINS`. The default is `http://localhost:5173` and `http://127.0.0.1:5173`. A same-origin dashboard served by this process does not need that setting.
