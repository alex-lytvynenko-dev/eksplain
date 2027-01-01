# Development

How eksplain is built, run and tested. For a gentler introduction, see [How it works](how-it-works.md).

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
  with an optional `endpoint_url`: point it at moto for the mock environment, or leave it unset and set
  `EKSPLAIN_AWS_ENABLED=true` for real AWS endpoints and the normal credential chain. Either collector failing degrades gracefully (`None`/soft-fail);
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

## Repository layout

| Path | What it is |
|---|---|
| `backend/` | FastAPI service, collectors, checks, and unit tests |
| `frontend/` | React dashboard (Vite, TypeScript, TanStack Query) |
| `deploy/` | VM provisioning, image build, and the Helm chart |
| `scenarios/` | Manifests and expected findings for each check |
| `docs/` | Check reference and design notes |
| `tests/e2e/` | Scenario runner used against a live API |
| `.bb/` | Shared rules and role skills for coding agents working in [bb](https://getbb.app) |

## Requirements

- Python 3.12 and [uv](https://docs.astral.sh/uv/)
- Node.js 20 or newer
- kubectl and Helm, for cluster deploy
- A kubeconfig. The mock cluster flow expects it at `~/.kube/eksplain-config`.

Mac setup:

```bash
make bootstrap-mac
make setup
```

## Run it locally

Backend, from `backend/`:

```bash
uv sync --all-extras
uv run uvicorn eksplain.main:app --reload --app-dir src --port 8000
```

The endpoint reference is in [docs/api.md](api.md). Interactive OpenAPI is at `http://localhost:8000/docs`.

Dashboard, from `frontend/` (see [dashboard.md](dashboard.md)):

```bash
npm install
npm run dev
```

The dev server proxies API calls to `http://localhost:8000` (`frontend/.env.development`).

Point the backend at a cluster with `KUBECONFIG`. For AWS, set the usual `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, and `AWS_DEFAULT_REGION`. Set `EKSPLAIN_AWS_ENDPOINT_URL` when the API should go to moto. For real AWS, leave it unset and set `EKSPLAIN_AWS_ENABLED=true` and `EKSPLAIN_EKS_CLUSTER_NAME`.

### AWS settings

| Setting | Real EKS | Mock lab |
|---|---|---|
| `EKSPLAIN_AWS_ENABLED` | `true` | unset (on, because an endpoint is set) |
| `EKSPLAIN_AWS_ENDPOINT_URL` | unset, so boto3 uses each service's default AWS endpoint | `http://<vm-ip>:5005` (moto) |
| `EKSPLAIN_EKS_CLUSTER_NAME` | your cluster's name | `demo` |
| `EKSPLAIN_AWS_REGION` / `AWS_DEFAULT_REGION` | your cluster's region | `us-east-1` |
| Credentials | IRSA, an instance profile, or real static keys | `eksplain`/`eksplain` static keys |

## Tests

```bash
make lint
make typecheck
make test
```

`make check` runs everything that needs no cluster: these three plus the frontend lint and build. Run `make setup` once to install dependencies and the pre-push hook, which runs `make check` before every push. CI runs the same target.

`make test-ui` runs the browser tests against a made-up cluster, without a cluster or AWS. `make scenario ID=pod.crashloop LIVE=1` checks one scenario against the mock cluster using your local code, then cleans up. `make e2e` checks a live API against every scenario that is already applied.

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

## Mock lab

The mock lab is a small real cluster with a fake AWS, used to develop eksplain. `make deploy` builds the image on a Linux host from your working copy (`deploy/build_and_import.sh`), loads it into k3s and runs `helm upgrade --install`.

For the lab, `make deploy` publishes a NodePort service on port 30080. The in-cluster process serves both `/api/*` and the dashboard.

A mock environment (k3s plus moto, seeded with an EKS-shaped cluster and the scenarios) is provisioned with:

```bash
make vm-provision LIVE=1
make kubeconfig LIVE=1
make scenarios LIVE=1
```

`make scenarios-clean` removes the scenario workloads.

moto keeps its data in memory, so the `eksplain-moto` service seeds it again on every start. The mock AWS account comes back on its own after a reboot.

Targets that can change the mock environment refuse to run without `LIVE=1`, check that `VM_HOST` and the saved kubeconfig are the same machine, and hold a lock so that only one runs at a time. `make env-status` is read-only and needs none of this.

The targets reach the mock host over SSH through the alias `pi`. To use another arm64 or amd64 Linux host, pass `VM_HOST=<alias>` to any target, for example `make vm-provision deploy verify-all VM_HOST=server LIVE=1`. The alias's `HostName` must be an IP address, not an mDNS name like `host.local`: pods cannot resolve `.local` names, and the k3s API certificate is issued for the IP.
