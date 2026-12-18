# kdiag

kdiag inspects a Kubernetes cluster, runs diagnostic checks, and shows the results in a dashboard. The checks cover everyday cluster problems and a set of Amazon EKS conditions such as version skew, IRSA, aws-auth, VPC CNI address pressure, the EBS CSI driver, and the AWS Load Balancer Controller.

The backend is read-only against the cluster. It collects a snapshot, runs pure checks over that snapshot, and publishes findings over a REST API and a server-sent events stream. The dashboard is a React app. In a cluster install, the same backend process serves the built frontend.

AWS calls go through boto3 with a configurable endpoint, so the same code can talk to a moto mock or to a real account.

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
- A kubeconfig. The mock cluster flow expects it at `~/.kube/kdiag-config`.

Mac setup:

```bash
make bootstrap-mac
```

## Run it locally

Backend, from `backend/`:

```bash
uv sync --all-extras
uv run uvicorn kdiag.main:app --reload --app-dir src --port 8000
```

The endpoint reference is in [docs/api.md](docs/api.md). Interactive OpenAPI is at `http://localhost:8000/docs`.

Dashboard, from `frontend/`:

```bash
npm install
npm run dev
```

The dev server proxies API calls to `http://localhost:8000` (`frontend/.env.development`).

Point the backend at a cluster with `KUBECONFIG`. For AWS, set the usual `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, and `AWS_DEFAULT_REGION`. Set `KDIAG_AWS_ENDPOINT_URL` when the API should go to moto instead of real AWS.

## Tests

```bash
make lint
make typecheck
make test
```

`make test` runs the backend unit tests. `make ui-e2e` runs the Playwright specs against a running backend. `make e2e` applies the scenarios and checks the live API.

## Deploy

`deploy/helm/kdiag` installs the backend and dashboard into a cluster. The image is built on a Linux host (`deploy/build_and_import.sh`) and loaded into k3s. `make deploy` builds that image and runs `helm upgrade --install`.

The chart publishes a NodePort service on port 30080. The in-cluster process serves both `/api/*` and the dashboard.

A mock environment (k3s plus moto, seeded with an EKS-shaped cluster and the scenarios) is provisioned with:

```bash
make vm-provision
make kubeconfig
make scenarios
```

`make scenarios-clean` removes the scenario workloads.
