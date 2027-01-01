"""Pydantic models for a point-in-time snapshot of Kubernetes cluster state.

Populated by k8s_collector.py. Checks (checks/*.py) are pure functions over these
models — they never call the Kubernetes API directly (project architecture convention).

The shape here is deliberately broad enough for all node, service, storage and
workload checks (node.notready, svc.noendpoints, pvc.unbound,
workload.noresources, dns.coredns, ...)
so collectors don't need a second pass.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from pydantic import BaseModel, Field

IRSA_ROLE_ARN_ANNOTATION = "eks.amazonaws.com/role-arn"
"""ServiceAccount annotation key IRSA uses to bind an IAM role. Shared constant (not
duplicated as a literal) between `runner.py` (which needs to know which ARNs to ask
`aws_collector.py` to look up) and `checks/eks_irsa.py` (which needs the same key to
read the annotation back off each ServiceAccount) so the two can never drift apart."""


class ContainerState(BaseModel):
    """Flattened view of a Kubernetes ContainerState (waiting/running/terminated are
    mutually exclusive in the real API; here at most one set of fields is non-None)."""

    waiting_reason: str | None = None
    waiting_message: str | None = None
    terminated_reason: str | None = None
    terminated_exit_code: int | None = None
    terminated_message: str | None = None
    running_started_at: datetime | None = None


class ContainerStatus(BaseModel):
    name: str
    ready: bool
    restart_count: int
    image: str
    state: ContainerState
    last_state: ContainerState
    log_excerpt: str | None = None
    """Last ~20 lines of the previous terminated container's log, fetched by the
    collector only for containers that look crashed/OOMKilled. None if unavailable
    (no previous container, fetch failed, or RBAC denied — soft-degrade)."""
    init: bool = False


# The kubelet forgets a container's crash loop after it has run this long.
_CRASH_LOOP_RESET = timedelta(minutes=10)


def is_crash_looping(container: ContainerStatus, pod_phase: str, now: datetime) -> bool:
    """Whether the container is in a crash loop, including the moments between two
    restarts, when it runs or has just exited and does not say CrashLoopBackOff."""
    state, last = container.state, container.last_state
    if state.waiting_reason == "CrashLoopBackOff":
        return True
    # One restart can be anything. "Unknown" is what a reboot of the node leaves.
    if container.restart_count < 2 or last.terminated_exit_code is None:
        return False
    if last.terminated_reason == "Unknown" or pod_phase in ("Succeeded", "Failed"):
        return False
    if state.terminated_exit_code is not None:
        return state.terminated_exit_code != 0 or last.terminated_exit_code == 0
    started = state.running_started_at
    return started is not None and now - started < _CRASH_LOOP_RESET


class PodInfo(BaseModel):
    name: str
    namespace: str
    uid: str | None = None
    phase: str
    node_name: str | None = None
    labels: dict[str, str] = Field(default_factory=dict)
    owner_kind: str | None = None
    owner_name: str | None = None
    containers: list[ContainerStatus] = Field(default_factory=list)
    start_time: datetime | None = None
    creation_timestamp: datetime | None = None
    pvc_claim_names: list[str] = Field(default_factory=list)
    """Names of PersistentVolumeClaims referenced by this pod's spec.volumes (via
    persistentVolumeClaim.claimName), used by pvc.unbound to find a Pending consumer
    pod for WaitForFirstConsumer-mode StorageClasses."""


class NodeInfo(BaseModel):
    name: str
    uid: str | None = None
    labels: dict[str, str] = Field(default_factory=dict)
    conditions: dict[str, str] = Field(default_factory=dict)
    """condition type -> status, e.g. {"Ready": "True", "MemoryPressure": "False"}"""
    instance_type: str | None = None
    capacity: dict[str, str] = Field(default_factory=dict)
    allocatable: dict[str, str] = Field(default_factory=dict)


class ServiceInfo(BaseModel):
    name: str
    namespace: str
    type: str
    selector: dict[str, str] = Field(default_factory=dict)
    cluster_ip: str | None = None
    creation_timestamp: datetime | None = None
    """Used by eks.lb_controller to apply its grace period before flagging a
    type: LoadBalancer Service with no external IP."""
    load_balancer_ingress_count: int = 0
    """len(status.loadBalancer.ingress) — 0 means no external IP/hostname has been
    provisioned for this Service yet (only meaningful for type: LoadBalancer)."""
    load_balancer_class: str | None = None
    ports: list[str] = Field(default_factory=list)
    """Port numbers and port names, both as strings."""


class ServiceEndpointsInfo(BaseModel):
    name: str
    namespace: str
    address_count: int


class StorageClassInfo(BaseModel):
    name: str
    provisioner: str
    volume_binding_mode: str | None = None
    is_default: bool = False


class PvcInfo(BaseModel):
    name: str
    namespace: str
    phase: str
    storage_class: str | None = None
    creation_timestamp: datetime | None = None


class ConfigMapInfo(BaseModel):
    name: str
    namespace: str
    data: dict[str, str] = Field(default_factory=dict)


class ServiceAccountInfo(BaseModel):
    name: str
    namespace: str
    annotations: dict[str, str] = Field(default_factory=dict)


class WorkloadContainerInfo(BaseModel):
    """Per-container resources presence, read from the workload's pod template spec
    (not pod status) so workload.noresources can roll findings up per workload
    instead of per pod replica."""

    name: str
    has_requests: bool
    has_limits: bool


class ConditionInfo(BaseModel):
    type: str
    status: str
    reason: str | None = None
    message: str | None = None
    last_transition: datetime | None = None


class WorkloadInfo(BaseModel):
    kind: str
    """Deployment | DaemonSet | StatefulSet"""
    name: str
    namespace: str
    desired_replicas: int | None = None
    ready_replicas: int | None = None
    available_replicas: int | None = None
    containers: list[WorkloadContainerInfo] = Field(default_factory=list)
    pod_labels: dict[str, str] = Field(default_factory=dict)
    """Labels of the pod template."""
    conditions: list[ConditionInfo] = Field(default_factory=list)


class IngressBackendInfo(BaseModel):
    service: str
    port: str | None = None


class IngressInfo(BaseModel):
    name: str
    namespace: str
    ingress_class: str | None = None
    backends: list[IngressBackendInfo] = Field(default_factory=list)
    address_count: int = 0
    creation_timestamp: datetime | None = None


class IngressClassInfo(BaseModel):
    name: str
    controller: str | None = None
    is_default: bool = False


class JobInfo(BaseModel):
    name: str
    namespace: str
    cronjob: str | None = None
    """Name of the CronJob that owns the Job."""
    creation_timestamp: datetime | None = None
    conditions: list[ConditionInfo] = Field(default_factory=list)


class CronJobInfo(BaseModel):
    name: str
    namespace: str
    suspended: bool = False
    schedule: str = ""


class HpaInfo(BaseModel):
    name: str
    namespace: str
    target_kind: str
    target_name: str
    min_replicas: int | None = None
    max_replicas: int
    current_replicas: int | None = None
    creation_timestamp: datetime | None = None
    conditions: list[ConditionInfo] = Field(default_factory=list)


class WebhookInfo(BaseModel):
    """One webhook of a Validating- or MutatingWebhookConfiguration."""

    configuration: str
    kind: str
    """ValidatingWebhookConfiguration | MutatingWebhookConfiguration"""
    name: str
    failure_policy: str = "Fail"
    service_namespace: str | None = None
    service_name: str | None = None
    """None for a webhook that is called by URL."""
    resources: list[str] = Field(default_factory=list)
    namespace_selected: bool = False
    """True if a selector limits the webhook to some namespaces or objects."""


class EventInfo(BaseModel):
    namespace: str
    reason: str
    type: str
    message: str
    involved_kind: str
    involved_name: str
    count: int = 1
    last_timestamp: datetime | None = None


class CrdVersionInfo(BaseModel):
    name: str
    served: bool
    deprecated: bool = False
    deprecation_warning: str | None = None
    example_instance_count: int | None = None
    """Best-effort count of CR instances found using this group/version/kind. `None`
    if it could not be determined (API error, soft-degrade), not
    necessarily zero."""


class CrdInfo(BaseModel):
    name: str
    """The CRD object's own metadata.name, e.g. `widgets.example.com`."""
    group: str
    kind: str
    plural: str
    scope: str
    versions: list[CrdVersionInfo] = Field(default_factory=list)


class ClusterSnapshot(BaseModel):
    k8s_version: str
    nodes: list[NodeInfo] = Field(default_factory=list)
    pods: list[PodInfo] = Field(default_factory=list)
    services: list[ServiceInfo] = Field(default_factory=list)
    endpoints: list[ServiceEndpointsInfo] = Field(default_factory=list)
    pvcs: list[PvcInfo] = Field(default_factory=list)
    storage_classes: list[StorageClassInfo] = Field(default_factory=list)
    configmaps: list[ConfigMapInfo] = Field(default_factory=list)
    service_accounts: list[ServiceAccountInfo] = Field(default_factory=list)
    workloads: list[WorkloadInfo] = Field(default_factory=list)
    events: list[EventInfo] = Field(default_factory=list)
    crds: list[CrdInfo] = Field(default_factory=list)
    karpenter_crds_present: bool = False
    aws_auth_unreadable: bool = False
    """True if reading aws-auth failed for another reason than "not found"."""
    # None: eksplain could not list them (no permission), which is not the same as none.
    ingresses: list[IngressInfo] | None = None
    ingress_classes: list[IngressClassInfo] | None = None
    jobs: list[JobInfo] | None = None
    cronjobs: list[CronJobInfo] | None = None
    hpas: list[HpaInfo] | None = None
    webhooks: list[WebhookInfo] | None = None
    collected_at: datetime
