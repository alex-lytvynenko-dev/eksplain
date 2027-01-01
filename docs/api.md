# REST API

The eksplain backend is a JSON API under `/api`. There is no authentication. In development the server listens on port 8000. A cluster install serves the same API on the Helm service, NodePort 30080.

Interactive OpenAPI is at `/docs`. The machine-readable schema is at `/openapi.json`.

Timestamps are ISO 8601 strings in UTC. A query value that is not one of the documented enums, or a `limit` / `offset` outside its range, returns `422`.

A background loop runs a scan about every `EKSPLAIN_SCAN_INTERVAL_SECONDS` seconds (default 60). `POST /api/scan` starts one immediately. Each finished scan replaces the previous findings. Nothing older than the latest scan is kept.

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
  "aws_reachable": true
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
  "cluster_readable": true,
  "cluster_error": null,
  "last_scan_at": "2026-12-18T15:04:05.123456Z"
}
```

Before a successful collection, counts are `0` and the version fields are `null`.

`cluster_readable` is `true` or `false` for the last finished scan, and `null` before the first one. `cluster_error` holds that scan's collection error. `health_score` is `null` unless `cluster_readable` is `true`, so an unread cluster is never scored as healthy. Otherwise it is an integer from 0 to 100:

```
max(0, min(100, 100 - 25*critical - 10*high - 3*medium - 1*low))
```

`info` findings do not change the score.

## GET /api/findings

The latest findings. Filters are combined with AND. `total` is the filtered count, before paging.

| Query | Default | Meaning |
|---|---|---|
| `severity` | none | One severity value |
| `category` | none | One category value |
| `namespace` | none | Exact `resource.namespace` |
| `check_id` | none | Exact check id, such as `pod.crashloop` |
| `limit` | `100` | Page size, from 1 to 1000 |
| `offset` | `0` | Number of filtered findings to skip |

```json
{
  "items": [],
  "total": 0
}
```

`items` is an array of findings.

## GET /api/findings/{id}

One finding from the latest scan.

`404` with body `{"detail": "finding not found"}` when the id is absent. Ids from a previous scan disappear after the next scan replaces the list.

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

The registered checks. `description` is the same string as `title`.

```json
[
  {
    "id": "pod.crashloop",
    "title": "Pod in CrashLoopBackOff",
    "category": "workload",
    "description": "Pod in CrashLoopBackOff"
  }
]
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

Sent immediately after `scan_finished`. The payload is the count, not the finding objects. Read `GET /api/findings` for the records.

## CORS

Browser calls from another origin are allowed for the origins in `EKSPLAIN_CORS_ORIGINS`. The default is `http://localhost:5173` and `http://127.0.0.1:5173`. A same-origin dashboard served by this process does not need that setting.
