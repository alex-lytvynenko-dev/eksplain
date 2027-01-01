# Changelog

All notable changes to eksplain are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/). Before 1.0, minor versions may include breaking changes.

## [Unreleased]

## [0.3.1] - 2027-01-01

### Changed

- Alerts have one line per problem, titled as on the screens, and a replaced pod does not send a new one.
- History is about problems too: a replaced pod is neither a fixed problem nor a new one, and gone pods are listed under their workload's name.

### Fixed

- A pod in a crash loop no longer shows as fixed in the moments between two restarts.
- A node in an unknown node group says so on the node map, not "under pressure".
- Custom resources are counted only for deprecated versions, which ends the permission warnings of every scan.

## [0.3.0] - 2027-01-01

### Added

- `docker run` on macOS and Windows reaches a cluster on the same computer (`127.0.0.1` in the kubeconfig).
- The EKS permissions as a policy file, `deploy/iam/eksplain-readonly-policy.json`.
- Chart values `alerts.*` and `publicUrl` for webhook alerts.
- Five checks: stuck Deployment rollouts, failed Jobs and CronJobs, autoscalers that cannot scale, broken Ingress routes and admission webhooks that nothing answers. The chart's ClusterRole now also lists ingresses, ingress classes, jobs, cronjobs, autoscalers and webhook configurations. After an upgrade that keeps the old role, these checks show as skipped.
- The History page shows whether alerts are on and can send a test.
- Alerts: new findings are sent to a Slack or other webhook (`EKSPLAIN_ALERT_WEBHOOK_URL`), with `GET /api/alerts` and `POST /api/alerts/test`.
- `GET /api/history` marks scans in which AWS did not answer or a check crashed (`aws_skipped`, `failed_checks`).

### Changed

- The health score counts problems instead of objects and no longer drops to 0: `100 * 75 / (75 + penalty)`. Scores in older history were computed the old way.
- The HTML, Markdown and CSV reports downloaded from the dashboard now list the same problems, titles and fix steps as the screens.
- On a phone the first problems come before the node map.
- The history chart shows dates, and dashes the scans in which checks were skipped, because their score may be too high.
- The Checks page says in plain words what each check looks for.
- The README starts with a clip and screenshots. Architecture, tests and the mock lab moved to `docs/development.md`.

### Fixed

- No more false alarms for: a missing `aws-auth` on clusters that use access entries or that eksplain may not read; Services that are new or whose workload is scaled to 0; node groups being created or updated; nodes with prefix delegation; old scheduling events of placed pods; IAM roles that could not be looked up or belong to another account; CoreDNS on EKS Auto Mode.
- Now reported: faults in init containers, `InvalidImageName`, OOM kills of Jobs, pods waiting for GPUs or pod slots, volume claims with a missing StorageClass or stuck although the EBS driver runs, claims of EKS's in-tree `gp2` class, and health issues of node groups.
- Several containers of one pod, or versions of one CRD, are one finding with one ID.

## [0.2.1] - 2027-01-01

### Fixed

- `helm upgrade` from 0.1.0 failed with Helm 4 (`spec.strategy.rollingUpdate: Forbidden`).
- `helm upgrade --reuse-values` from 0.1.0 failed on the missing `persistence` value.

## [0.2.0] - 2027-01-01

### Added

- A new dashboard, built around the lighthouse from the README:
  - Overview: the health score and what it loses points for, a map of nodes and pods with the faulty ones lit up, and the problems to fix first.
  - Problems: findings with one cause are one problem, named after the object and the fact. Each has steps with commands to copy, and can be muted. Filters, search and report download.
  - Checks: what ran, what passed, and what was skipped and why.
  - History: the health score over time, and which problems are new or fixed.
  - A dark and a light theme, and a layout for phones. Nothing is loaded from outside the cluster.
- `GET /api/map`: which pod runs on which node. `GET /api/checks` now includes each check's latest result.
- `make test-ui`: browser tests of the dashboard with a made-up cluster, also run by GitHub Actions. `python -m tests.sim.serve` serves that cluster to work on the screens.
- A published image for amd64 and arm64 (`ghcr.io/alex-lytvynenko-dev/eksplain`) and Helm chart (`oci://ghcr.io/alex-lytvynenko-dev/charts/eksplain`).
- `docker run` with your kubeconfig. For an EKS kubeconfig, the cluster name, region and profile are taken from it.
- Chart option `persistence.enabled` to keep findings history on a volume.
- Findings history that survives a restart: when each finding was first seen, what is new or resolved, and the health score over time (`/api/changes`, `/api/history`).
- Muting a finding, a check in one namespace, or a check everywhere, with an optional reason and expiry. Muted findings do not count against the health score.
- Report download as HTML, Markdown, CSV or JSON (`/api/export`).
- `GET /api/findings` can search (`q`), and now lists the worst findings first and leaves out muted ones.
- `make check`: one gate for lint, types, unit tests and the frontend build. A pre-push hook (`make setup`) and GitHub Actions run it.
- Guard tests: every check needs docs, a unit test and a live scenario; the Helm chart may only grant read verbs; the AWS collector may only call approved read-only operations.
- `make scenario ID=<id>`: verify one scenario against the mock lab without a deploy.
- `make env-status`: a read-only health report for the mock lab.
- Agent rules and role skills for bb under `.bb/`.
- `docs/how-it-works.md`: a short guide to the project and the mock lab for newcomers.
- A simulator in `backend/tests/sim/`: random clusters with known problems, run through the real Kubernetes collector and all checks. It lists the known gaps.

### Changed

- The chart installs with no settings: real AWS is the default, EKS checks turn on when `aws.clusterName` is set, and static credentials are off.
- The chart's service is `ClusterIP` instead of a NodePort. Use a port-forward, or set `service.type=NodePort`.
- `Dockerfile.backend` builds the dashboard itself, so it works on a fresh clone.
- `eks.version` uses four more read-only AWS permissions: `eks:DescribeClusterVersions`, `eks:ListAddons`, `eks:DescribeAddon` and `eks:DescribeAddonVersions`. Without them the scan still works, but support dates come from a built-in table and add-ons are not checked.
- Targets that change the mock lab need `LIVE=1`, check that `VM_HOST` matches the saved kubeconfig, and run one at a time.
- `VM_HOST` defaults to `pi` instead of `server`.
- Scenarios are not applied unless the cluster is at its clean baseline.

### Fixed

- The dashboard no longer shows "100 Healthy" when the cluster cannot be read. It says so, shows no score, and `GET /api/cluster` returns `health_score: null` with the new `cluster_readable` and `cluster_error` fields.
- `eks.version` on real clusters: support dates come from AWS instead of invented values, and add-on versions come from the EKS API instead of tags that only the mock lab has.
- `pvc.unbound` had a live scenario but no expected finding, so the scenario run never verified it.
- `make check` could pass on macOS although a tool had failed, because GNU Make 3.81 ignores `.SHELLFLAGS`.
- `make deploy` now replaces the running pod. The image tag never changed, so Kubernetes kept the old version running.
- `make deploy` removes only older eksplain images from the mock host. Before, it deleted every untagged docker image there.
- `make verify-backend` removes the scenarios it applied.
- Mock lab: the mock AWS data is seeded again whenever the moto service starts. Before, a host reboot left moto empty and every EKS check was skipped until `make vm-provision` was run again.

## [0.1.0] - 2026-12-22

First public release.

### Added

- Read-only diagnostic backend (FastAPI): collects a Kubernetes snapshot and an AWS snapshot, runs pure checks over them, and publishes findings through a REST API and a server-sent events stream.
- 20 checks. Kubernetes: `pod.crashloop`, `pod.oomkilled`, `pod.imagepull`, `pod.pending.resources`, `pod.pending.scheduling`, `pod.probes`, `pvc.unbound`, `node.notready`, `svc.noendpoints`, `dns.coredns`, `workload.noresources`, `api.deprecated`. EKS: `eks.version`, `eks.cni.ip_exhaustion`, `eks.auth`, `eks.irsa`, `eks.nodegroup`, `eks.ebs_csi`, `eks.lb_controller`, `eks.aws_unreachable`.
- React dashboard (Vite, TypeScript, TanStack Query, Tailwind), served by the backend in a cluster install.
- Helm chart with a read-only `ClusterRole` (`get`/`list`/`watch` only), NodePort service on 30080, and IRSA or static-credential options for AWS.
- Real AWS support without code changes: leave `EKSPLAIN_AWS_ENDPOINT_URL` unset and set `EKSPLAIN_AWS_ENABLED=true`.
- Mock lab: k3s plus moto provisioned over SSH, with a broken-workload scenario for every check. `VM_HOST` selects the host, including a Raspberry Pi 5.
- Documentation: README, API reference, check reference and dashboard notes. Apache-2.0 license.

### Known limitations

- Findings are held in memory. They are lost when the pod restarts, and no scan history is kept.
- The API and dashboard have no authentication. Do not expose the NodePort service to untrusted networks; use a port-forward, an ingress with auth, or a network policy.
- The AWS checks have been exercised against moto only, not yet against a real EKS cluster.
- Verification runs through the `make verify-*` targets against the mock lab. There is no CI pipeline and no published container image: build `Dockerfile.backend` yourself.
- Python 3.12 only.
