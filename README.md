<p align="center">
  <img src="docs/images/hero.svg" alt="eksplain: a lighthouse beam picks out one faulty container on a cargo ship. Slogan: Sheds light on every fault." width="100%">
</p>

# eksplain

**Find what is broken in your Kubernetes or Amazon EKS cluster, see the evidence, and learn how to fix it.**

[![Release](https://img.shields.io/github/v/release/alex-lytvynenko-dev/eksplain?color=D9A441)](https://github.com/alex-lytvynenko-dev/eksplain/releases)
[![License](https://img.shields.io/badge/license-Apache--2.0-1D5560)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-1D5560)
![Cluster access: read-only](https://img.shields.io/badge/cluster_access-read--only-1D5560)

eksplain inspects a Kubernetes cluster, runs diagnostic checks, and shows the results in a dashboard. The checks cover everyday cluster problems and a set of Amazon EKS conditions such as version skew, IRSA, aws-auth, VPC CNI address pressure, the EBS CSI driver, and the AWS Load Balancer Controller.

The backend is read-only against the cluster. It collects a snapshot, runs pure checks over that snapshot, and publishes findings over a REST API and a server-sent events stream. The dashboard is a React app. In a cluster install, the same backend process serves the built frontend.

AWS calls go through boto3 with a configurable endpoint, so the same code can talk to a moto mock or to a real account.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/findings-dark.png">
  <img src="docs/images/findings-light.png" alt="The Findings page, listing problems with severity, category, check, and resource" width="100%">
</picture>

<sub>The Findings page, showing sample data.</sub>

[Run it locally](#run-it-locally) · [Deploy](#deploy) · [Checks](docs/checks.md) · [REST API](docs/api.md)

## Architecture

```
Collector (k8s client / boto3) -> Pydantic Snapshot -> Checks (pure functions) -> Finding list
                                                                                       |
                                                                                       v
                                                      ScanStore (in-memory) -> REST API + SSE -> Dashboard
```

- **Collectors** (`backend/src/eksplain/collectors/`) are the only code that talks to the Kubernetes API
  or AWS. `k8s_collector.py` uses the official sync `kubernetes` client (paginated `list_*` calls,
  `limit`/`_continue`), run off the event loop via `run_in_threadpool`. `aws_collector.py` uses boto3
  against a configurable `endpoint_url` — point it at moto for the mock environment, or leave it unset
  for the real AWS credential chain. Either collector failing degrades gracefully (`None`/soft-fail);
  neither can crash a scan or block the other.
- **Checks** (`backend/src/eksplain/checks/`) are pure functions: `Snapshot -> list[Finding]`. They never
  call an API directly, which is what makes them trivially unit-testable with static fixtures and
  safe to run inside a thread pool alongside each other.
- **Runner** (`runner.py`) orchestrates one scan: collect both snapshots, run every registered check,
  merge findings into an in-memory `ScanStore`, and fan them out over SSE. A background loop re-scans
  on an interval (`EKSPLAIN_SCAN_INTERVAL_SECONDS`); `POST /api/scan` triggers one immediately.
- **API** (`api/routes.py`, `api/sse.py`) is a thin, stateless read layer over the `ScanStore` — see
  `docs/api.md` for the full endpoint reference.
- **RBAC**: the Helm chart's `ClusterRole` only ever grants `get`/`list`/`watch` (plus `get` on
  `pods/log`) — no write verb exists anywhere in the chart. eksplain cannot modify the cluster it
  inspects.

## Adding a new check

1. Decide the `check_id` (e.g. `pod.something`), its `Category`, and default `Severity`
   (`backend/src/eksplain/models.py`).
2. Add whatever raw data it needs to `collectors/k8s_snapshot.py`/`aws_snapshot.py` (the Pydantic
   snapshot models) and populate it in `collectors/k8s_collector.py`/`aws_collector.py` — keep list
   calls paginated and wrap anything that can fail in a soft-degrade (log + return `None`/`[]`, never
   raise out of the collector).
3. Write `backend/src/eksplain/checks/<name>.py`: a pure function matching the `Check` protocol in
   `checks/base.py` (`id`, `title`, `category`, `run(snapshot) -> list[Finding]`). No API calls here —
   if you find yourself wanting one, it belongs in a collector instead.
4. Register it in `checks/registry.py`'s `CHECKS` list.
5. Add a positive and a negative/clean fixture under `backend/tests/fixtures/` and a test in
   `backend/tests/unit/` asserting both.
6. Document the detection logic, evidence shape, and remediation in `docs/checks.md`.
7. Add a live scenario under `scenarios/<check_id>/` (a `manifest.yaml` + `expected.json`, or an
   `apply.sh`/`cleanup.sh` pair for anything that mutates shared cluster state rather than creating
   its own namespace — see `scenarios/dns.coredns/` for an example) so `make scenarios` /
   `tests/e2e/check_scenarios.py` exercise it against a real cluster, not just fixtures.

## Pointing at a real EKS cluster

eksplain's AWS access is entirely behind a configurable `endpoint_url` — the mock environment and a real
account use the exact same code path, swapped by configuration only:

1. Point `KUBECONFIG` at the real cluster (or run eksplain in-cluster with the Helm chart, which uses the
   pod's own ServiceAccount token automatically).
2. Unset `EKSPLAIN_AWS_ENDPOINT_URL` (or don't set it) so boto3 falls back to its normal credential chain
   (IRSA, an instance profile, `~/.aws/credentials`, env vars — whatever's appropriate for where eksplain
   runs) instead of moto.
3. Set `EKSPLAIN_AWS_REGION`/`AWS_DEFAULT_REGION` to the cluster's real region, and point the Helm
   chart's `aws.endpointUrl`/`aws.existingSecret` values at nothing (unset) / a real credentials
   Secret respectively — see `deploy/helm/eksplain/values.yaml`'s comments.
4. Grant the identity eksplain runs as **read-only** IAM permissions for `eks:Describe*`/`eks:List*`,
   `ec2:DescribeSubnets`, and `iam:GetRole` — the exact calls `aws_collector.py` makes. Nothing in
   this project ever calls a write/mutating AWS API.
5. The Kubernetes-side RBAC (the Helm chart's `ClusterRole`) is already real-cluster-ready as-is —
   it's the same read-only role used against the mock environment.

No code changes are required for any of the above — this is enforced by `aws_collector.py` building a
plain `boto3.session.Session()` and never special-casing the mock endpoint.

## Checks

Generic Kubernetes checks include crash loops, OOMKilled, image pull failures, pending pods, unbound PVCs, failing probes, NotReady nodes, services with no endpoints, CoreDNS, missing resource requests, and deprecated APIs.

EKS checks include cluster and add-on version, CNI IP exhaustion, aws-auth, IRSA, managed node groups, the EBS CSI driver, and load balancer provisioning.

Detection notes for each check are in [docs/checks.md](docs/checks.md). Broken-workload fixtures live under `scenarios/`.

## Repository layout

| Path | What it is |
|---|---|
| `backend/` | FastAPI service, collectors, checks, and unit tests |
| `frontend/` | React dashboard (Vite, TypeScript, TanStack Query, Tailwind) |
| `deploy/` | VM provisioning, image build, and the Helm chart |
| `scenarios/` | Manifests and expected findings for each check |
| `docs/` | Check reference and design notes |
| `tests/e2e/` | Scenario runner used against a live API |

## Requirements

- Python 3.12 and [uv](https://docs.astral.sh/uv/)
- Node.js 20 or newer
- kubectl and Helm, for cluster deploy
- A kubeconfig. The mock cluster flow expects it at `~/.kube/eksplain-config`.

Mac setup:

```bash
make bootstrap-mac
```

## Run it locally

Backend, from `backend/`:

```bash
uv sync --all-extras
uv run uvicorn eksplain.main:app --reload --app-dir src --port 8000
```

The endpoint reference is in [docs/api.md](docs/api.md). Interactive OpenAPI is at `http://localhost:8000/docs`.

Dashboard, from `frontend/`:

```bash
npm install
npm run dev
```

The dev server proxies API calls to `http://localhost:8000` (`frontend/.env.development`).

Point the backend at a cluster with `KUBECONFIG`. For AWS, set the usual `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, and `AWS_DEFAULT_REGION`. Set `EKSPLAIN_AWS_ENDPOINT_URL` when the API should go to moto instead of real AWS.

## Tests

```bash
make lint
make typecheck
make test
```

`make test` runs the backend unit tests. `make ui-e2e` runs the Playwright specs against a running backend. `make e2e` applies the scenarios and checks the live API.

## Deploy

`deploy/helm/eksplain` installs the backend and dashboard into a cluster. The image is built on a Linux host (`deploy/build_and_import.sh`) and loaded into k3s. `make deploy` builds that image and runs `helm upgrade --install`.

The chart publishes a NodePort service on port 30080. The in-cluster process serves both `/api/*` and the dashboard.

A mock environment (k3s plus moto, seeded with an EKS-shaped cluster and the scenarios) is provisioned with:

```bash
make vm-provision
make kubeconfig
make scenarios
```

`make scenarios-clean` removes the scenario workloads.

## License

Copyright 2026 Oleksiy Lytvynenko.

Licensed under the [Apache License, Version 2.0](LICENSE). See [NOTICE](NOTICE).
