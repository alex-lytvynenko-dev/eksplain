<p align="center">
  <img src="docs/images/hero.svg" alt="eksplain: a lighthouse beam picks out one faulty container on a cargo ship. Slogan: Sheds light on every fault, for Kubernetes and Amazon EKS." width="100%">
</p>

# eksplain

**Find what is broken in your Kubernetes or Amazon EKS cluster, see the evidence, and learn how to fix it.**

[![Release](https://img.shields.io/github/v/release/alex-lytvynenko-dev/eksplain?color=D9A441)](https://github.com/alex-lytvynenko-dev/eksplain/releases)
[![License](https://img.shields.io/badge/license-Apache--2.0-1D5560)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-1D5560)
![Cluster access: read-only](https://img.shields.io/badge/cluster_access-read--only-1D5560)

eksplain inspects a Kubernetes cluster, runs diagnostic checks, and shows the results in a dashboard. The checks cover everyday cluster problems and a set of Amazon EKS conditions such as version skew, IRSA, aws-auth, VPC CNI address pressure, the EBS CSI driver, and the AWS Load Balancer Controller.

The backend is read-only against the cluster. It collects a snapshot, runs pure checks over that snapshot, and publishes findings over a REST API and a server-sent events stream. It remembers when each finding appeared and was resolved, lets you mute one, sends new problems to Slack or a webhook, and exports a report (see the [API reference](docs/api.md)). The dashboard is a React app. In a cluster install, the same backend process serves the built frontend.

AWS calls go through boto3 with a configurable endpoint, so the same code can talk to a moto mock or to a real account.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/overview-dark.png">
  <img src="docs/images/overview-light.png" alt="The Overview page: the health score, a map of the nodes and pods with the faulty ones lit up, and the problems to fix first" width="100%">
</picture>

<sub>The Overview page, showing sample data.</sub>

[Quick start](#quick-start) · [Install in EKS](#install-in-an-eks-cluster) · [Develop](#run-it-locally) · [Mock lab](#deploy) · [How it works](docs/how-it-works.md) · [Checks](docs/checks.md) · [REST API](docs/api.md)

## Quick start

Run eksplain on your computer against the cluster your `kubectl` points at. It needs only Docker:

```bash
docker run --rm -p 127.0.0.1:8000:8000 \
  -v ~/.kube:/root/.kube:ro -v ~/.aws:/root/.aws:ro -v eksplain-data:/data \
  ghcr.io/alex-lytvynenko-dev/eksplain
```

Then open <http://localhost:8000>. eksplain only reads from the cluster and from AWS.

- **EKS:** if your kubeconfig came from `aws eks update-kubeconfig`, eksplain takes the cluster name, region and profile from it and runs the EKS checks too. The AWS CLI is in the image. With SSO, run `aws sso login` first.
- **Credentials in environment variables:** leave out the `~/.aws` line and add `-e AWS_ACCESS_KEY_ID -e AWS_SECRET_ACCESS_KEY -e AWS_SESSION_TOKEN`.
- **A local cluster** (kind, k3s, minikube) whose kubeconfig says `127.0.0.1`: on Linux, replace `-p 127.0.0.1:8000:8000` with `--network host` and append `uvicorn eksplain.main:app --host 127.0.0.1` after the image name.

To run it inside a cluster instead:

```bash
helm install eksplain oci://ghcr.io/alex-lytvynenko-dev/charts/eksplain -n eksplain --create-namespace
kubectl -n eksplain port-forward svc/eksplain 8000:8000
```

eksplain has no login, so do not expose it to a network you do not trust.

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

## Install in an EKS cluster

The Kubernetes checks work with a plain `helm install`. The EKS checks also need a cluster name, a region and permission to read AWS.

| Setting | Real EKS | Mock lab |
|---|---|---|
| `EKSPLAIN_AWS_ENABLED` | `true` | unset (on, because an endpoint is set) |
| `EKSPLAIN_AWS_ENDPOINT_URL` | unset, so boto3 uses each service's default AWS endpoint | `http://<vm-ip>:5005` (moto) |
| `EKSPLAIN_EKS_CLUSTER_NAME` | your cluster's name | `demo` |
| `EKSPLAIN_AWS_REGION` / `AWS_DEFAULT_REGION` | your cluster's region | `us-east-1` |
| Credentials | IRSA, an instance profile, or real static keys | `eksplain`/`eksplain` static keys |

With the Helm chart:

1. There is nothing to build: the chart pulls the published image, for amd64 or arm64.
2. Create an IAM role with **read-only** permissions for `eks:DescribeCluster`, `eks:ListNodegroups`,
   `eks:DescribeNodegroup`, `eks:DescribeClusterVersions`, `eks:ListAddons`, `eks:DescribeAddon`,
   `eks:DescribeAddonVersions`, `ec2:DescribeSubnets` and `iam:GetRole`, the exact calls
   `aws_collector.py` makes. Nothing in this project calls a write or mutating AWS API.

   `eks:DescribeClusterVersions` and `eks:DescribeAddonVersions` have
   [no resource type](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonelastickubernetesservice.html),
   so they need `"Resource": "*"`. `eks:DescribeAddon` is authorized against the add-on, not the cluster,
   so a policy scoped to the cluster ARN denies it; allow
   `arn:<partition>:eks:<region>:<account>:addon/<cluster-name>/*/*` (add-on name, then UUID).
   `eks:DescribeClusterVersions`, `eks:DescribeAddonVersions`, `eks:ListAddons` and
   `eks:DescribeAddon` are used only by `eks.version`. Without them every other check still works: `eks.version` takes support dates from a
   built-in table and does not report on add-ons.
3. Install with IRSA:

   ```bash
   helm upgrade --install eksplain oci://ghcr.io/alex-lytvynenko-dev/charts/eksplain -n eksplain --create-namespace \
     --set aws.clusterName=<cluster-name> \
     --set aws.region=<region> \
     --set serviceAccount.annotations."eks\.amazonaws\.com/role-arn"=<role-arn>
   ```

   To use static keys instead of IRSA, set `aws.useStaticCredentials=true` and set `aws.existingSecret` to a
   Secret with keys `access-key-id` and `secret-access-key`. Leave it `false` with IRSA: boto3 prefers
   key variables over a web identity token.

   To keep findings history across pod restarts, add `--set persistence.enabled=true`. On EKS this
   needs the EBS CSI driver and a default StorageClass.
4. Leave `aws.clusterName` empty for a Kubernetes-only install; the `eks.*` checks then report nothing and no
   `eks.aws_unreachable` finding is raised.

The Kubernetes-side RBAC (the chart's `ClusterRole`) needs no change: it is the same read-only role used
against the mock environment.

## Checks

Generic Kubernetes checks include crash loops, OOMKilled, image pull failures, pending pods, unbound PVCs, failing probes, NotReady nodes, services with no endpoints, CoreDNS, missing resource requests, and deprecated APIs.

EKS checks include cluster and add-on version, CNI IP exhaustion, aws-auth, IRSA, managed node groups, the EBS CSI driver, and load balancer provisioning.

Detection notes for each check are in [docs/checks.md](docs/checks.md). Broken-workload fixtures live under `scenarios/`.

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

The endpoint reference is in [docs/api.md](docs/api.md). Interactive OpenAPI is at `http://localhost:8000/docs`.

Dashboard, from `frontend/`:

```bash
npm install
npm run dev
```

The dev server proxies API calls to `http://localhost:8000` (`frontend/.env.development`).

Point the backend at a cluster with `KUBECONFIG`. For AWS, set the usual `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, and `AWS_DEFAULT_REGION`. Set `EKSPLAIN_AWS_ENDPOINT_URL` when the API should go to moto. For real AWS, leave it unset and set `EKSPLAIN_AWS_ENABLED=true` and `EKSPLAIN_EKS_CLUSTER_NAME`.

## Tests

```bash
make lint
make typecheck
make test
```

`make check` runs everything that needs no cluster: these three plus the frontend lint and build. Run `make setup` once to install dependencies and the pre-push hook, which runs `make check` before every push. CI runs the same target.

`make test-ui` runs the browser tests against a made-up cluster, without a cluster or AWS. `make scenario ID=pod.crashloop LIVE=1` checks one scenario against the mock cluster using your local code, then cleans up. `make e2e` checks a live API against every scenario that is already applied.

## Deploy

This section is about the mock lab used to develop eksplain. `make deploy` builds the image on a Linux host from your working copy (`deploy/build_and_import.sh`), loads it into k3s and runs `helm upgrade --install`.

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

## License

Copyright 2026 Oleksiy Lytvynenko.

Licensed under the [Apache License, Version 2.0](LICENSE). See [NOTICE](NOTICE).
