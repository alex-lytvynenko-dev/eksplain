# eksplain check reference

One section per check: what it detects, the exact detection logic, evidence shape,
severity, and remediation guidance. Generic Kubernetes checks come first, followed by the EKS-specific ones.

Health score, computed by `GET /api/cluster`:

```
penalty = sum over problems of 25 (critical), 10 (high), 3 (medium) or 1 (low)
score   = round(100 * 75 / (75 + penalty))
```

A problem is one check on one workload (`finding.problem`), counted once with its worst
finding, so five crashing pods of one Deployment count once. `workload.noresources` and
`eks.ebs_csi` are one problem for the whole cluster. `info` and muted findings do not
count. The curve starts at 100 and never reaches 0, so fixing a problem raises the score
on a badly broken cluster too.

---

## pod.crashloop

- **Title**: Pod in CrashLoopBackOff
- **Category**: `workload`
- **Severity**: `high`
- **Detection**: a container's current status has `state.waiting.reason ==
  "CrashLoopBackOff"`. Between two restarts a looping container runs or has just
  exited instead, so a container with at least two restarts also counts while it has
  exited with an error, or has run for less than 10 minutes since the last exit. A
  restart caused by a node reboot (reason `Unknown`) does not count.
- **Evidence**:
  - `container`: container name
  - `restart_count`: current restart count
  - `last_exit_code`: exit code of the last terminated instance of the container, if
    known
  - `last_terminated_reason`: reason string from `lastState.terminated.reason`, if
    known
  - `log_excerpt`: last ~20 lines of the previous terminated container's log,
    fetched via `read_namespaced_pod_log(..., previous=True, tail_lines=20)`. May be
    `None` if there was no previous container instance, or the log fetch failed
    (403/404/other API error) — this is a soft-degrade, not a scan failure.
- **Probable cause**: the container is repeatedly crashing and being restarted by
  the kubelet.
- **Remediation**: inspect the log excerpt and last exit code/reason. Common causes:
  application startup error, missing config/secret, failing dependency, bad
  image/entrypoint. Use `kubectl logs <pod> -c <container> --previous` and
  `kubectl describe pod <pod>`.
- **Per pod**: init containers are read too. A pod has one finding; `containers` lists every
  container with the fault, and the other fields describe the first.
- **Scenario**: `scenarios/pod.crashloop/` — a container whose entrypoint exits 1
  immediately, in namespace `eksplain-scenario-pod-crashloop`.

## pod.oomkilled

- **Title**: Container OOMKilled
- **Category**: `workload`
- **Severity**: `high`
- **Detection**: a container's `lastState.terminated.reason == "OOMKilled"`
  (checked independently of the container's *current* state/phase — a container can
  have been OOMKilled and already restarted into a healthy `Running` state, and this
  check still flags the fault since it already occurred and may recur).
- **Evidence**:
  - `container`: container name
  - `exit_code`: terminated exit code (137 for a SIGKILL-based OOM kill)
  - `restart_count`: current restart count
- **Probable cause**: the container exceeded its memory limit and was killed by the
  kernel OOM killer.
- **Remediation**: raise the memory limit if actual usage is legitimate, or
  investigate a possible memory leak. Compare the configured limit
  (`kubectl describe pod <pod>`) against observed usage
  (`kubectl top pod <pod> --containers`).
- **Per pod**: init containers are read too. A pod has one finding; `containers` lists every
  container with the fault, and the other fields describe the first.
- **Failed Jobs**: a container that is still terminated with `OOMKilled` (never restarted)
  counts too.
- **Scenario**: `scenarios/pod.oomkilled/` — a container with a very low memory
  limit and a workload that deliberately allocates past it, in namespace
  `eksplain-scenario-pod-oomkilled`.

## pod.pending.resources

- **Title**: Pod Pending — insufficient CPU/memory
- **Category**: `scheduling`
- **Severity**: `medium`
- **Detection**: a `Pending` pod without a node that has a `Warning`/`FailedScheduling` event saying
  `Insufficient <resource>` (CPU, memory, GPU, ...) or `Too many pods`. `short_of` in the
  evidence lists what is short.
- **Evidence**:
  - `event_messages`: list of matching event messages (raw scheduler text, e.g.
    `"0/2 nodes are available: 2 Insufficient cpu."`)
  - `event_count`: sum of the matching events' `count` field (how many times the
    scheduler retried and hit the same wall)
- **Probable cause**: no node currently has enough free CPU or memory to satisfy the
  pod's resource requests.
- **Remediation**: scale the cluster/nodegroup, reduce the pod's resource requests,
  or free capacity on existing nodes. `kubectl describe pod <pod>` shows the exact
  resource and amount that was short.
- **Not in scope for this check** : a `FailedScheduling`
  event whose message does not match the cpu/memory substrings above (e.g. taint,
  affinity, or node-selector mismatches) is handled by the sibling check
  `pod.pending.scheduling`, including an "unclassified scheduling failure" fallback
  for messages matching neither known pattern, so a real failure is never silently
  dropped.
- **Scenario**: `scenarios/pod.pending.resources/` — a pod requesting an
  unsatisfiable amount of CPU (e.g. `cpu: 1000`), in namespace
  `eksplain-scenario-pod-pending-resources`.

## pod.imagepull

- **Title**: Pod image pull failing
- **Category**: `workload`
- **Severity**: `high`
- **Detection**: a container's current status has `state.waiting.reason` in
  `{"ImagePullBackOff", "ErrImagePull"}`.
- **Evidence**:
  - `container`: container name
  - `image`: the image reference the container is trying to pull
  - `waiting_reason`: `ImagePullBackOff` or `ErrImagePull`
  - `waiting_message`: the kubelet's waiting message (usually names the registry
    error — not found, unauthorized, manifest unknown, etc.)
- **Probable cause**: the container cannot pull its image.
- **Remediation**: check the image name/tag for typos, confirm the image exists in
  the registry, and verify `imagePullSecrets`/registry credentials. `kubectl describe
  pod <pod>` shows the full pull error.
- **Per pod**: init containers are read too. A pod has one finding; `containers` lists every
  container with the fault, and the other fields describe the first.
- `InvalidImageName` counts as a failed download.
- **Scenario**: `scenarios/pod.imagepull/` — a pod referencing an image on a bogus,
  unresolvable registry host, in namespace `eksplain-scenario-pod-imagepull`.

## pod.pending.scheduling

- **Title**: Pod Pending — scheduling constraint
- **Category**: `scheduling`
- **Severity**: `medium`
- **Detection**: pod `phase == "Pending"` AND at least one `Warning`/
  `FailedScheduling` event for that pod whose message does **not** match
  `pod.pending.resources`'s "Insufficient cpu/memory" pattern (the exact same
  private helper, `_is_insufficient_resources_event`, is imported directly from
  `pod_pending_resources.py` so the two checks can never diverge in how they
  classify a message). Among the remaining (non-resource) events:
  - if any message matches a known taint/affinity/nodeSelector wording pattern
    (`didn't match pod's node affinity/selector`, `didn't match node selector`,
    `had untolerated taint`, `node(s) didn't match`, etc.), the finding names that
    constraint (`evidence.classified == true`);
  - otherwise it still fires this check as an **unclassified scheduling failure**
    (`evidence.classified == false`, with the raw message(s) in
    `evidence.unclassified_event_messages`) so a real failure is never silently
    dropped just because its wording doesn't match a known pattern.
- **Evidence**:
  - `event_messages`: all non-resource `FailedScheduling` messages for the pod
  - `event_count`: sum of their `count` fields
  - `classified`: whether a known constraint pattern matched
  - `unclassified_event_messages`: present only when `classified == false`
- **Probable cause**: a taint toleration, node affinity/selector, or pod
  (anti-)affinity rule the scheduler couldn't satisfy on any node — or, in the
  unclassified case, an unrecognized `FailedScheduling` reason (see the raw message).
- **Remediation**: `kubectl describe pod <pod>` for the exact failing predicate; add
  a toleration, relax the nodeSelector/affinity, or add matching nodes.
- A pod that already has a node is skipped: its scheduling events are history.
- **Scenario**: `scenarios/pod.pending.scheduling/` — a pod with a `nodeSelector`
  matching no node in the mock cluster, in namespace
  `eksplain-scenario-pod-pending-scheduling`.

## pvc.unbound

- **Title**: PersistentVolumeClaim stuck Pending
- **Category**: `storage`
- **Severity**: `high`
- **Detection**: a PVC `Pending` for at least `settings.pvc_grace_period_s` (default 120s) when
  - its StorageClass does not exist, or it names none and the cluster has no default, or
  - its class binds `Immediate`, or
  - its class is `WaitForFirstConsumer` and a Pending pod uses it.
  `storageClassName: ""` is skipped (bound by hand). EBS claims are left to `eks.ebs_csi`
  only while no EBS CSI driver runs; with the driver, a stuck one is reported here.
- **Evidence**:
  - `storage_class`, `volume_binding_mode`, `provisioner`
  - `age_seconds`, `grace_period_seconds`
  - `pending_consumer_pod`: the blocking consumer pod's name (WaitForFirstConsumer
    case only), else `null`
- **Probable cause**: no provisioner is satisfying this StorageClass.
- **Remediation**: confirm the StorageClass's provisioner is installed/healthy and
  underlying capacity/quota is available. `kubectl describe pvc <pvc>` shows
  provisioning events.
- **Scenario**: `scenarios/pvc.unbound/` — our own StorageClass
  (`eksplain-broken-immediate`, provisioner `example.com/no-such-provisioner`,
  `volumeBindingMode: Immediate`, distinct from the real gp2/gp3 classes so there's
  no ambiguity against `eks.ebs_csi`) and a PVC requesting it, in namespace
  `eksplain-scenario-pvc-unbound`. The StorageClass is cluster-scoped, so
  `scenarios/pvc.unbound/cleanup.sh` deletes it explicitly (a namespace delete alone
  wouldn't).

## pod.probes

- **Title**: Pod failing liveness probe repeatedly
- **Category**: `workload`
- **Severity**: `medium`
- **Detection**: container `restart_count >= 2` AND at least one `Warning`/
  `Unhealthy` event for that pod whose message mentions a liveness probe failure
  (substring `"liveness probe failed"`, case-insensitive) AND that event is
  "recent" (see below).
- **Event recency window**: Kubernetes Events have a cluster-wide
  TTL (~1h by default) and `restart_count` never decreases, so without a recency
  bound a single transient probe blip would keep firing this check for up to ~1h
  after the problem self-healed — a false positive that persists long after the
  real condition has cleared, worse than a one-off miss since it looks like an
  ongoing problem on the dashboard. Rather than depending on wall-clock
  `datetime.now()` (which would make this check impure and break fixed-timestamp
  test fixtures as real time passes), "recent" is judged relative to the **newest
  `last_timestamp` seen anywhere else in the same scan's event list** — a
  reference point intrinsic to the snapshot itself, not the wall clock. A
  liveness/Unhealthy event within `settings.probe_event_recency_s` (default
  `900`s / 15 min, `EKSPLAIN_PROBE_EVENT_RECENCY_S`) of that reference still counts;
  older events are treated as stale and ignored. If nothing in the snapshot has a
  timestamp at all, there is nothing to judge staleness against, so this
  soft-degrades to treating every event as recent rather than assuming every
  event is stale.
- **Threshold choice — why `restartCount >= 2`, not a higher number**:
  kubelet's restart backoff is exponential (10s/20s/40s/80s/160s/300s-max)
  *regardless of why* the container restarted, and the `pod.crashloop`
  scenario already needs ~5 minutes of wall-clock budget to reach even 1-2
  restarts (`tests/e2e/check_scenarios.py`'s ~5-minute retry budget). A restart-count
  threshold of 5 could need 10+ minutes to converge live. Requiring `restartCount >=
  2` **and** a corroborating `Unhealthy`/liveness event keeps the check specific (an
  isolated low restart count with no probe-failure event is more likely a plain
  crash, already covered by `pod.crashloop`) while staying convergent within the
  existing e2e budget.
- **Evidence**:
  - `containers`: `[{name, restart_count}, ...]` for containers at/above threshold
  - `event_messages`, `event_count`: matching Unhealthy/liveness event messages
- **Probable cause**: the pod's liveness probe keeps failing, so the kubelet
  repeatedly restarts the container.
- **Remediation**: check the probe definition (path/port/command,
  timeoutSeconds/initialDelaySeconds) against actual startup behaviour, and check
  application logs. `kubectl describe pod <pod>` shows recent probe events.
- **Scenario**: `scenarios/pod.probes/` — a container with `exec: ["false"]` as its
  liveness probe (`periodSeconds: 2, failureThreshold: 1`), in namespace
  `eksplain-scenario-pod-probes`.

## node.notready

- **Title**: Node NotReady or under resource pressure
- **Category**: `node`
- **Severity**: `critical`
- **Detection**: node condition `Ready != "True"`, OR any of
  `MemoryPressure`/`DiskPressure`/`PIDPressure == "True"`.
- **Evidence**: `ready_condition`, `pressure_conditions` (only the `True` ones),
  `all_conditions` (the full map).
- **Probable cause**: kubelet/container-runtime unhealthy, or genuine resource
  exhaustion on the node.
- **Remediation**: `kubectl describe node <node>`, check node system logs; free
  memory/disk/PIDs or replace/resize the node for pressure conditions.
- **No live e2e scenario**: the VM's k3s cluster is a single node
  hosting the whole mock environment under test — forcing it NotReady would be
  destructive. Unit-fixture-only (`tests/unit/test_node_notready.py`); no
  `scenarios/node.notready/` directory exists.

## svc.noendpoints

- **Title**: Service has no ready endpoints
- **Category**: `networking`
- **Severity**: `high`
- **Detection**: a Service with a non-empty `spec.selector` (excludes
  headless/externalName/selector-less Services) whose Endpoints object has zero
  ready addresses (or no Endpoints object at all).
- **Evidence**: `selector`, `address_count`, `endpoints_object_present`.
- **Probable cause**: no running, ready Pod matches the Service's selector.
- **Remediation**: confirm a matching Deployment/Pod exists and is Ready
  (`kubectl get pods -l <selector> -n <namespace>`), and that labels match exactly.
- Not reported: a Service younger than `EKSPLAIN_SVC_GRACE_PERIOD_S` (60s), or one whose
  workloads are all scaled to 0.
- **Scenario**: `scenarios/svc.noendpoints/` — a Service with
  `selector: {app: nonexistent-xyz}`, in namespace
  `eksplain-scenario-svc-noendpoints`.

## dns.coredns

- **Title**: CoreDNS unhealthy
- **Category**: `networking`
- **Severity**: `critical`
- **Detection**: kube-system `coredns` Deployment `status.availableReplicas == 0`
  (or the Deployment is missing entirely — equally fatal to cluster DNS), OR any
  coredns pod (matched by label `k8s-app=kube-dns`, falling back to a `coredns-`
  name prefix) is in CrashLoopBackOff.
- **Evidence**: `deployment_present`, `available_replicas`, `desired_replicas`,
  `crashlooping_pods` (when applicable).
- **Probable cause**: in-cluster DNS resolution is broken or degraded.
- **Remediation**: `kubectl -n kube-system get deploy coredns` /
  `logs -l k8s-app=kube-dns --previous`. Common causes: bad Corefile ConfigMap,
  resource limits too low, or scaled to 0.
- Not reported on a cluster whose nodes all run EKS Auto Mode: CoreDNS is then a system
  service on each node, not a Deployment.
- **Scenario**: `scenarios/dns.coredns/` — **mutates real shared cluster state**
  rather than an isolated namespace: `apply.sh` captures the real
  `kube-system/coredns` Deployment's current replica count to
  `/tmp/eksplain-coredns-original-replicas`, then scales it to 0; `cleanup.sh` restores
  the captured count (defaulting to 1 if the capture file is missing) and polls
  `kubectl wait --for=condition=Available` before exiting, so the cluster's DNS is
  never left broken for whatever runs after it. `deploy/scenarios_apply.sh` was
  generalized to run `apply.sh`/`cleanup.sh` when a scenario directory defines them.

## workload.noresources

- **Title**: Workload container has no resource requests or limits
- **Category**: `workload`
- **Severity**: `low`
- **Detection**: for each Deployment/DaemonSet/StatefulSet, any container in its pod
  template spec with an empty `resources.requests` **and** an empty
  `resources.limits` (both entirely unset — a container missing only one of the two
  is not flagged). Collected once per workload from the pod template spec (not
  derived from pod status), so this rolls up to **one Finding per workload**, not one
  per pod replica.
- **Evidence**: `containers_missing_resources` (list of container names),
  `container_count`.
- **Out of scope**: a container with *one* of requests/limits set
  but not the other (e.g. a request with no memory limit — a real,
  noisy-neighbor/overcommit risk on EKS) produces no finding anywhere in the
  19-check set; only the both-unset case is flagged, by design, to avoid noise on
  partially-configured containers.
- **Probable cause**: unpredictable scheduling/QoS behaviour from unset
  requests/limits.
- **Remediation**: add `resources.requests`/`resources.limits` sized from observed
  usage (`kubectl top pod --containers`).
- **Scenario**: `scenarios/workload.noresources/` — a 2-replica Deployment whose
  container specifies no `resources` block at all, in namespace
  `eksplain-scenario-workload-noresources`.

## api.deprecated

- **Title**: Deprecated API version still served
- **Category**: `workload` (reused rather than adding a new `Category` enum member —
  see the module docstring in `api_deprecated.py` for the reasoning).
- **Severity**: `medium`
- **Detection** — two paths:
  1. **CRD-based, live-tested**: any CustomResourceDefinition in the cluster with a
     served version marked `deprecated: true`
     (`apiextensions.k8s.io/v1 CustomResourceDefinition.spec.versions[].deprecated` /
     `.deprecationWarning` — a real, generic CRD feature). This is the only path
     wired into `run()`.
  2. **Static built-in GVK table, unit-tested only**: `KNOWN_DEPRECATED_BUILTIN_GVKS`
     in `api_deprecated.py` is a `dict[(apiVersion, kind), note]` scaffold for future
     best-effort coverage against a real EKS cluster. **Not** wired into `run()` or
     exercised live — most legacy deprecated GVKs (`extensions/v1beta1`,
     `batch/v1beta1 CronJob`, `policy/v1beta1 PodDisruptionBudget`, etc.) are fully
     REMOVED on current k8s minors, so `kubectl apply`-ing one would just fail with
     "no matches for kind," proving nothing live. Wiring this table into real
     detection would need generic cluster-wide object discovery (listing every
     resource type, not just the fixed set `k8s_collector.py` targets today) — out
     of scope for now. Same unit-only/live split as `eks.ebs_csi`/
     `eks.lb_controller`.
- **Evidence** (CRD path): `crd`, `group`, `kind`, `deprecated_version`,
  `deprecation_warning`, `served_versions`, `example_instance_count` (best-effort
  count of CR instances using that version — `null` if it couldn't be determined,
  not necessarily zero; collector soft-degrades).
- **Known limitation — `example_instance_count`**: populating this
  field requires a `list_cluster_custom_object` call against the CRD's own
  `apiGroups: [<crd's group>]` — RBAC this chart cannot grant ahead of time for an
  arbitrary, cluster-specific CRD group in a generic Helm chart (`clusterrole.yaml`
  only grants rights on the CRD *definitions* themselves, via
  `apiextensions.k8s.io/customresourcedefinitions`, not the custom resources those
  definitions describe). In practice this means `example_instance_count` is `null`
  on essentially every real/in-cluster deployment with any RBAC-governed CRD
  (Karpenter, cert-manager, most ingress controllers, etc.) — including this
  project's own mock environment's `api.deprecated` scenario, once run in-cluster
  rather than against an admin kubeconfig. It is a best-effort, frequently-`null`
  diagnostic hint, never a value the check's own firing logic depends on. Kept
  (rather than dropped) since it costs nothing extra when it does resolve and
  degrades safely (never crashes a scan) when it doesn't.
- **Probable cause**: the CRD still serves a version marked deprecated.
- **Remediation**: migrate clients/manifests to a newer served version, then stop
  serving the deprecated one.
- One finding per CRD; `deprecated_versions` lists all of them.
- **Scenario**: `scenarios/api.deprecated/` — `manifest.yaml` creates a CRD we define
  ourselves (`eksplainwidgets.eksplain.io`) with two served versions, the older
  (`v1alpha1`) marked `deprecated: true`. `apply.sh` then waits for the CRD to reach
  `condition=Established` and applies one example `EksplainWidget` CR instance using the
  deprecated version — split out of the manifest because a CRD and a CR of its own
  kind applied in the same `kubectl apply -f` call aren't guaranteed to be ready
  together (verified live: applying both at once failed with "no matches for kind").
  The CRD is cluster-scoped, so `scenarios/api.deprecated/cleanup.sh` deletes it
  explicitly (also removing the CR instance).

## eks.version

- **Title**: EKS cluster or add-on version issue
- **Category**: `eks_control_plane`
- **Severity**: `high` or `medium`, see below
- **Detection** — two independent signals, both read from `AwsSnapshot` (no k8s-side
  data needed). "Today" is the day the snapshot was collected, in UTC.
  1. **Cluster version** (`AwsSnapshot.version_support`, from
     `DescribeClusterVersions`). Past standard support => `high`; within 90 days of its
     end => `medium`; otherwise no finding.
     - If that call failed, or AWS returned neither a status nor an end date for the
       version, the check uses `EKS_SUPPORT_CALENDAR` in `eks_version.py`, a copy of
       the [AWS release calendar](https://docs.aws.amazon.com/eks/latest/userguide/kubernetes-versions.html)
       read on 2026-12-25. The two sources are never mixed.
     - With the built-in table, a version older than its oldest entry (1.32) is past
       standard support => `high`, without a date. A version newer than the table, or
       one that cannot be parsed => no finding.
  2. **Add-on versions** (`AwsSnapshot.addons`, from `ListAddons`, `DescribeAddon` and
     `DescribeAddonVersions`). An installed add-on older than **every** version AWS
     lists as compatible with the cluster's version => `high`. The `-eksbuild.N` suffix
     is compared too. No finding if the installed version is merely missing from the
     list, the list is empty, data was not collected, or any version involved is not of
     the form `vX.Y.Z[-eksbuild.N]`.
  - One Finding per issue (not rolled up): the cluster-version signal and each
    incompatible add-on get their own Finding/resource.
- **Limitations**:
  - Self-managed add-ons do not appear in `ListAddons`, so they are not checked.
  - Each AWS call fails softly on its own. Without the IAM permissions for the add-on
    calls (see the README), add-ons are silently not checked; the backend log has an
    `eks_addons_not_collected`, `eks_addon_not_collected` or
    `eks_addon_versions_not_collected` warning.
- **Evidence**:
  - Cluster-version finding: `cluster_version`, `version_status` (as AWS reports it),
    `standard_support_end`, `extended_support_end`, `days_remaining` (until the end of
    standard support), `past_standard_support`, `support_data_source` (AWS or the
    built-in table). Values that are not known are `null`.
  - Add-on finding: `addon`, `addon_version`, `min_compatible_version` (the oldest
    version AWS lists as compatible), `cluster_version`
- **Probable cause**: the cluster or add-on has not been upgraded in line with AWS's
  support and compatibility windows.
- **Remediation**: upgrade the cluster (`eksctl upgrade cluster` /
  `UpdateClusterVersion`). Extended support costs extra, and after it ends AWS upgrades
  the control plane automatically. For an add-on, update it to a version listed by
  `aws eks describe-addon-versions`.
- **Scenario**: `scenarios/eks.version/` — expectation-only (no `manifest.yaml`/
  `apply.sh`): the mock environment's EKS cluster `demo` is seeded at version `1.27`,
  which is older than the built-in table. moto implements none of the four calls, so
  the lab covers only the built-in table; the AWS data and the add-on signal are
  covered by unit tests.

## eks.cni.ip_exhaustion

- **Title**: VPC CNI IP address exhaustion risk
- **Category**: `eks_networking`
- **Severity**: `high`
- **Detection**: either
  - a subnet of a managed nodegroup has fewer than `EKSPLAIN_SUBNET_LOW_IP_THRESHOLD` (20)
    free addresses, or
  - a `Pending` pod on a node has a `FailedCreatePodSandBox` event saying `failed to assign
    an IP address` (reported per node). Pod counts are not compared with a table of instance
    types, which is wrong with prefix delegation and custom max-pods.
- **Evidence**: `available_ip_address_count`, `threshold`, `availability_zone`,
  `cidr_block` for a subnet; `instance_type`, `waiting_pods`, `event_messages` for a node.
- **Probable cause**: the subnet is nearly full, or the CNI has no address for new pods.
- **Remediation**: add a larger/additional subnet or free unused ENIs/IPs; for
  per-node exhaustion, scale out, use a larger instance type, or enable VPC CNI
  prefix delegation.
- **Scenario**: `scenarios/eks.cni.ip_exhaustion/` — expectation-only for the
  subnet signal (already true from the permanent baseline, `eksplain-subnet-c`);
  resource `name` is intentionally omitted in `expected.json` (wildcard — see
  `tests/e2e/check_scenarios.py`'s generalized `_matches`) since moto generates
  the subnet's actual `subnet_id` non-deterministically. The max-pods signal has
  no live scenario (`tests/unit/test_eks_cni_ip_exhaustion.py` only).

## eks.auth

- **Title**: aws-auth ConfigMap misconfigured
- **Category**: `eks_auth`
- **Severity**: `critical`
- **Detection**: depends on the cluster's authentication mode (`DescribeCluster`).
  - `API`: aws-auth is not used; nothing is reported.
  - `API_AND_CONFIG_MAP`: only a `mapRoles` that cannot be parsed, because managed
    nodegroups get access entries.
  - `CONFIG_MAP`, or no mode in the answer: a missing ConfigMap, one that cannot be parsed,
    or no `rolearn` for the role of an `ACTIVE` managed nodegroup. One finding, with all
    missing roles in `evidence.missing_role_arns`.
  A ConfigMap that cannot be read (for example 403) is never reported as missing.
  `mapUsers` is not inspected.
- **Evidence**: `missing_role_arns`, `mapped_role_arns`, `required_role_arns` (or
  `raw_map_roles`/`parse_error` for the malformed-YAML path).
- **Probable cause**: a nodegroup's node role was never mapped (or the whole
  ConfigMap was replaced/corrupted), so its nodes cannot join the cluster.
- **Remediation**: restore `mapRoles` to include an entry for every managed
  nodegroup's IAM role (`rolearn`, `username: system:node:{{EC2PrivateDNSName}}`,
  `groups: [system:bootstrappers, system:nodes]`).
- **Scenario**: `scenarios/eks.auth/` — **mutates real shared cluster state**,
  same pattern as `dns.coredns`: `apply.sh` captures the real aws-auth
  ConfigMap's `mapRoles` to a file, then patches it to `"[]"`; `cleanup.sh`
  rebuilds the ConfigMap from the captured file via `kubectl create
  --from-file ... --dry-run=client -o yaml | kubectl apply -f -` (never a JSON
  merge-patch string, so the restored multi-line YAML content never needs
  escaping), falling back to the known-good baseline content if the capture
  file is missing.

## eks.irsa

- **Title**: IRSA ServiceAccount references a missing IAM role
- **Category**: `eks_auth`
- **Severity**: `high`
- **Detection**: a ServiceAccount annotated `eks.amazonaws.com/role-arn`
  (`eksplain.collectors.k8s_snapshot.IRSA_ROLE_ARN_ANNOTATION`) whose IAM role lookup
  result in `AwsSnapshot.iam_roles` says `exists: false`. If the ARN was never
  looked up at all (missing from `iam_roles`), this soft-degrades to "no finding"
  rather than guessing. Trust-policy inspection is out of scope — a missing role
  is the primary signal.
- **Evidence**: `role_arn`.
- **Probable cause**: the annotated IAM role doesn't exist, so pods using this
  ServiceAccount can't assume an AWS identity.
- **Remediation**: create the missing IAM role (with a trust policy for this
  cluster's OIDC provider), or fix the annotation.
- Only `NoSuchEntity` counts as missing. A lookup that fails otherwise, and a role of
  another account than the cluster's, are not judged.
- **Scenario**: `scenarios/eks.irsa/` — expectation-only: the mock environment's
  `default/bad-irsa-sa` ServiceAccount is permanently seeded annotated with a
  role ARN (`eksplain-demo-missing-role`) that is deliberately never created —
  already true from the baseline. `default/good-irsa-sa` (role exists) is the
  live negative case, asserted by the unit tests rather than
  `check_scenarios.py` (which only asserts expected *positive* findings).

## eks.nodegroup

- **Title**: Managed nodegroup health issue
- **Category**: `eks_control_plane`
- **Severity**: `medium`
- **Detection** — two independent trigger conditions:
  1. **Nodegroup status != ACTIVE** (`AwsSnapshot.nodegroups[].status`).
     Unit-fixture-tested only — both of the mock environment's nodegroups are
     ACTIVE at baseline and moto doesn't offer a supported way to force a
     different status.
  2. **Node label inconsistent with nodegroup**: a node's
     `eks.amazonaws.com/nodegroup` label value doesn't match the `name` of any
     nodegroup EKS actually reports (`AwsSnapshot.nodegroups`). Live-tested.
- **Evidence**:
  - Nodegroup-status finding: `status`, `role_arn`
  - Node-label finding: `node_nodegroup_label`, `known_nodegroup_names`
- **Probable cause**: a stuck nodegroup update/scaling failure, or a node that
  joined without a matching real managed nodegroup (stale label, or
  self-managed node mislabelled as EKS-managed).
- **Remediation**: for a non-ACTIVE nodegroup, check its recent activity in the
  EKS console/`describe-nodegroup`; for a label mismatch, investigate how the
  node joined and correct or remove it.
- `CREATING`, `UPDATING` and `DELETING` are normal. An `ACTIVE` group with `health.issues`
  is reported, and the issues are in `health_issues`.
- **Scenario**: `scenarios/eks.nodegroup/` — relabels the k3s node's
  `eks.amazonaws.com/nodegroup` to `ng-ghost-nonexistent` (`apply.sh`, node name
  discovered dynamically via `kubectl get nodes -o jsonpath=...`, never
  hardcoded); `cleanup.sh` restores the captured original value
  (`ng-standard-1`). `expected.json`'s resource `name` is intentionally omitted
  (wildcard) since the node's hostname isn't known ahead of time.

## eks.ebs_csi

- **Title**: EBS CSI driver missing for in-use StorageClass
- **Category**: `eks_addons`
- **Severity**: `high`
- **Detection**: a PVC using a StorageClass whose provisioner is
  `ebs.csi.aws.com` (gp2/gp3-style) while no EBS-CSI-driver-ish Deployment or Pod
  exists anywhere in the cluster. Controller-presence heuristic:
  a case-insensitive `"ebs-csi"` substring match against either a workload's
  name or a pod's name — not an exact `ebs-csi-controller` equality, so the
  driver's real Helm-chart naming variations aren't missed. A `Bound` PVC is
  never flagged (if it's already bound, nothing is actually broken).
- **Evidence**: `storage_class`, `provisioner`, `phase`,
  `ebs_csi_controller_present` (always `false` when this fires).
- **Probable cause**: the AWS EBS CSI driver add-on was never installed, so no
  controller exists to provision the PVC's volume.
- **Remediation**: install the AWS EBS CSI driver add-on (`eksctl create addon
  --name aws-ebs-csi-driver` or its Helm chart) and ensure its controller
  Deployment is Running.
- **Overlap with `pvc.unbound`**: `pvc.unbound` already skips
  any PVC whose StorageClass provisioner is `ebs.csi.aws.com`, specifically so
  this check owns that case exclusively.
- **Negative case**: unit-fixture-only, not exercised live — the
  VM genuinely has no EBS CSI driver deployed anywhere (permanent fixture
  state), so there's nothing to stand up as a live "present and healthy"
  controller without faking one that provisions nothing anyway.
- The in-tree name `kubernetes.io/aws-ebs` (EKS's own `gp2` class) counts too, because the
  CSI driver serves those claims. Auto Mode's `ebs.csi.eks.amazonaws.com` is built in.
- **Scenario**: `scenarios/eks.ebs_csi/` — a PVC requesting the real `gp2`
  StorageClass plus a Pod that mounts it (required: `gp2`/`gp3` are
  `WaitForFirstConsumer`, so the PVC won't even attempt binding without a
  consumer pod scheduled), in namespace `eksplain-scenario-eks-ebs-csi`.

## eks.lb_controller

- **Title**: LoadBalancer Service never provisioned an external address
- **Category**: `eks_addons`
- **Severity**: `medium`
- **Detection**: a `type: LoadBalancer` Service with
  `status.loadBalancer.ingress` empty for at least `settings.lb_grace_period_s`
  (default `60`s, `EKSPLAIN_LB_GRACE_PERIOD_S` — shorter than `pvc.unbound`'s 120s
  default, chosen to keep the live e2e scenario converging quickly) since the
  Service was created. `evidence.controller_present` records whether an
  `aws-load-balancer-controller`-ish Deployment exists (same name-substring
  heuristic style as `eks.ebs_csi`) for diagnostic context, but does **not**
  gate whether the finding fires: in this mock environment (k3s ServiceLB
  disabled; no real cloud-provider integration) a
  `type: LoadBalancer` Service never gets an external IP from anything,
  controller or not, so gating on controller-absence would under-detect the
  same real-AWS symptom one layer further from the controller's own error
  state. Ingress resources are out of scope (not yet collected by
  `k8s_collector.py`) — Service type LoadBalancer is the primary, live-tested
  signal.
- **Evidence**: `controller_present`, `age_seconds`, `grace_period_seconds`.
- **Probable cause**: no `aws-load-balancer-controller` is deployed to
  provision a load balancer, or one is deployed but erroring (check its logs).
- **Remediation**: install/fix the AWS Load Balancer Controller add-on and
  check `kubectl describe svc` events plus the controller's logs for
  provisioning errors (IAM permissions, subnet tags, quota).
- **Negative case**: unit-fixture-only, same reasoning as
  `eks.ebs_csi`.
- Without the AWS Load Balancer Controller, EKS's built-in controller normally creates a
  Classic Load Balancer. The cause says so, and names Auto Mode or a `loadBalancerClass`.
- **Scenario**: `scenarios/eks.lb_controller/` — a `type: LoadBalancer` Service
  with no backing pods (not needed — it will never get an external address
  regardless), in namespace `eksplain-scenario-eks-lb-controller`.

## eks.aws_unreachable

- **Title**: AWS/EKS data unreachable this scan
- **Category**: `eks_control_plane`
- **Severity**: `info` (never deducts from the health score)
- **Not one of the 24 registered checks** — emitted directly by `runner.py::_execute`
  rather than a `checks/*.py` module, since it's a signal about *collection*
  failing, not something derivable from a `Snapshot` that was already successfully
  built.
- **Detection/trigger condition**: AWS collection is enabled
  (`settings.aws_collection_enabled`: `EKSPLAIN_AWS_ENABLED=true`, or unset with
  `EKSPLAIN_AWS_ENDPOINT_URL` configured — i.e. AWS collection was actually attempted
  this scan) AND
  `collect_aws_snapshot()` returned `None` (endpoint unreachable, a boto3 call
  raised, or any other soft-degraded AWS failure — see `aws_collector.py`'s own
  broad `except` clauses). Deliberately **not** emitted when AWS collection is
  turned off (`EKSPLAIN_AWS_ENABLED=false`, or unset with no endpoint URL) — that is a legitimate,
  deliberate k8s-only deployment choice, not a failure, and firing this on every
  single scan forever in that case would just be noise.
- **Why this exists**: before this was implemented, an unreachable AWS/moto
  endpoint caused all 7 `eks.*` checks to silently return zero findings each
  (`if snapshot.aws is None: return []`) — indistinguishable from the dashboard's
  point of view from "this cluster genuinely has no EKS issues." This finding
  makes that failure mode visible in the normal findings table/API with no
  frontend changes required.
- **Evidence**: `aws_endpoint_url` (the configured endpoint, or `null` for AWS's
  default endpoints), `eks_cluster_name`, `aws_region`.
- **Probable cause**: the AWS/moto endpoint is unreachable, credentials/permissions
  are invalid, or `EKSPLAIN_EKS_CLUSTER_NAME` names a cluster that does not exist.
- **Remediation**: confirm the endpoint is reachable from inside the cluster and
  that credentials are valid; this finding clears automatically on the next scan
  once AWS collection succeeds again.
- **Frontend**: `Overview.tsx` also renders a standalone amber notice banner when
  `GET /api/health`'s `k8s_reachable` or `aws_reachable` is `false`, independent of
  this finding — relying solely on a findings-table entry was judged too easy to
  miss for the primary "the dashboard itself can't see anything" failure mode.
- **No live scenario**: exercised manually by pointing `EKSPLAIN_AWS_ENDPOINT_URL` at
  an unreachable port; covered by unit tests in `tests/unit/test_runner.py`
  (`test_aws_unreachable_finding_emitted_when_aws_endpoint_configured_but_fails` /
  `..._not_emitted_when_aws_never_configured`).

## `_clean_baseline` (false-positive guard, not a check)

`scenarios/_clean_baseline/` is the false-positive guard (no critical findings may
appear in a clean baseline namespace): a 2-replica Deployment with proper
cpu/memory requests+limits and a passing liveness+readiness probe (nginx serving
`/`), a ClusterIP Service whose selector matches it (real ready endpoints), and a
PVC on the cluster's default `local-path` StorageClass (`WaitForFirstConsumer`)
consumed by a Pod in the same manifest (so it actually binds — proving `pvc.unbound`
doesn't false-positive on a normal WaitForFirstConsumer setup). Its `expected.json`
has no `check_id`; instead `{"clean_baseline": true, "namespace": "..."}`, asserted
by `tests/e2e/check_scenarios.py` as "no `critical`/`high` finding references a
resource in this namespace," not matched against a specific finding.

## deployment.rollout

- **Title**: Deployment rollout is stuck
- **Category**: `workload`
- **Severity**: `high`
- **Detection**: the Deployment has `Progressing=False` with `ProgressDeadlineExceeded`, or
  `ReplicaFailure=True` (quota, admission). A stalled rollout is not repeated when its pods
  already show why (crash loop, image pull, no node).
- **Evidence**: `reason`, `message`, `desired_replicas`, `available_replicas`.
- **Scenario**: `scenarios/deployment.rollout/`.

## job.failed

- **Title**: Job or CronJob failed
- **Category**: `workload`
- **Severity**: `high` for a CronJob, `medium` for a Job
- **Detection**: a Job with condition `Failed`. Jobs of a CronJob are judged by the newest finished
  one, and a suspended CronJob is skipped. A Job without a CronJob is reported for 7 days.
- **Evidence**: `job`, `reason`, `message`.
- **Scenario**: `scenarios/job.failed/`.

## hpa.unhealthy

- **Title**: Autoscaler cannot do its job
- **Category**: `workload`
- **Severity**: `medium`; `low` at the maximum
- **Detection**: `AbleToScale=False`; `ScalingActive=False` (not for `ScalingDisabled`, nor in the
  first 5 minutes); or `ScalingLimited` with `TooManyReplicas` at `maxReplicas`.
- **Evidence**: `target`, `condition`, `reason`, `message`, `current_replicas`, `max_replicas`.
- **Scenario**: `scenarios/hpa.unhealthy/`.

## ingress.broken

- **Title**: Ingress cannot route traffic
- **Category**: `networking`
- **Severity**: `high` for a missing Service or port, else `medium`
- **Detection**: a backend Service or Service port that does not exist; an `ingressClassName` that does
  not exist; or an AWS load balancer (ALB) Ingress without an address after 5 minutes.
  Backends with port `use-annotation` are ALB actions and are skipped.
- **Evidence**: `missing_services`, `wrong_ports`, `missing_ingress_class`, `no_address`.
- **Scenario**: `scenarios/ingress.broken/`.

## webhook.unavailable

- **Title**: Admission webhook has nothing to answer it
- **Category**: `workload`
- **Severity**: `critical` if it covers pods everywhere, else `high`
- **Detection**: a webhook with `failurePolicy: Fail` whose Service does not exist or has no ready
  endpoints. One finding per configuration. Webhooks called by URL are skipped.
- **Evidence**: `webhooks`, `service`, `service_exists`, `resources`.
- **Scenario**: `scenarios/webhook.unavailable/`.
