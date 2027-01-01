"""Talks to the Kubernetes API (official sync `kubernetes` client) and builds a
`ClusterSnapshot`. Exposes a single plain sync function, `collect_cluster_snapshot`,
which the runner calls via `starlette.concurrency.run_in_threadpool`.

All cluster/namespace-wide `list_*` calls go through `_paginate`, which pages with
`limit=500` + the `_continue` token until exhausted, so large clusters stay
cheap — no unpaginated `list_X_for_all_namespaces()` call is
made directly.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from typing import Any

import structlog
from kubernetes import client, config
from kubernetes.client import ApiException

from eksplain.collectors.host_access import reach_host_cluster
from eksplain.collectors.k8s_snapshot import (
    ClusterSnapshot,
    ConditionInfo,
    ConfigMapInfo,
    ContainerState,
    ContainerStatus,
    CrdInfo,
    CrdVersionInfo,
    CronJobInfo,
    EventInfo,
    HpaInfo,
    IngressBackendInfo,
    IngressClassInfo,
    IngressInfo,
    JobInfo,
    NodeInfo,
    PodInfo,
    PvcInfo,
    ServiceAccountInfo,
    ServiceEndpointsInfo,
    ServiceInfo,
    StorageClassInfo,
    WebhookInfo,
    WorkloadContainerInfo,
    WorkloadInfo,
    is_crash_looping,
)

logger = structlog.get_logger(__name__)

_PAGE_LIMIT = 500
_config_loaded = False


def _ensure_config_loaded() -> None:
    """Load kubeconfig (respects KUBECONFIG env var) for local/dev use, falling back
    to in-cluster config when deployed in the cluster. Loaded once per process."""
    global _config_loaded
    if _config_loaded:
        return
    try:
        # The kubernetes client ships a py.typed marker but these two functions are
        # themselves unannotated, so mypy flags the call as untyped even though the
        # rest of the client is otherwise type-checked (see pyproject.toml note).
        config.load_kube_config()  # type: ignore[no-untyped-call]
        configuration = client.Configuration.get_default_copy()
        reach_host_cluster(configuration)
        client.Configuration.set_default(configuration)
    except Exception:
        config.load_incluster_config()  # type: ignore[no-untyped-call]
    _config_loaded = True


def _paginate(list_fn: Callable[..., Any]) -> list[Any]:
    items: list[Any] = []
    cont: str | None = None
    while True:
        kwargs: dict[str, Any] = {"limit": _PAGE_LIMIT}
        if cont:
            kwargs["_continue"] = cont
        resp = list_fn(**kwargs)
        items.extend(resp.items)
        cont = getattr(resp.metadata, "_continue", None)
        if not cont:
            break
    return items


def _convert_state(state: Any) -> ContainerState:
    cs = ContainerState()
    if state is None:
        return cs
    if state.waiting is not None:
        cs.waiting_reason = state.waiting.reason
        cs.waiting_message = state.waiting.message
    if state.terminated is not None:
        cs.terminated_reason = state.terminated.reason
        cs.terminated_exit_code = state.terminated.exit_code
        cs.terminated_message = state.terminated.message
    if state.running is not None:
        cs.running_started_at = state.running.started_at
    return cs


def _fetch_previous_log(
    core: client.CoreV1Api, namespace: str, pod_name: str, container_name: str
) -> str | None:
    """Fetch the last ~20 lines of the previous terminated container's log. Any
    failure (403/404/other ApiException, or unexpected error) soft-degrades to None
    rather than aborting the collector/scan."""
    try:
        log: str = core.read_namespaced_pod_log(
            name=pod_name,
            namespace=namespace,
            container=container_name,
            previous=True,
            tail_lines=20,
        )
        return log
    except ApiException as exc:
        logger.warning(
            "pod_log_fetch_failed",
            pod=pod_name,
            namespace=namespace,
            container=container_name,
            status=exc.status,
        )
        return None
    except Exception:
        logger.warning(
            "pod_log_fetch_failed_unexpected",
            pod=pod_name,
            namespace=namespace,
            container=container_name,
            exc_info=True,
        )
        return None


def _convert_pod(core: client.CoreV1Api, pod: Any) -> PodInfo:
    meta = pod.metadata
    status = pod.status
    owner_kind: str | None = None
    owner_name: str | None = None
    if meta.owner_references:
        owner_kind = meta.owner_references[0].kind
        owner_name = meta.owner_references[0].name

    containers: list[ContainerStatus] = []
    init_statuses = status.init_container_statuses or []
    statuses = [(cs, True) for cs in init_statuses] + [
        (cs, False) for cs in status.container_statuses or []
    ]
    for raw_cs, is_init in statuses:
        state = _convert_state(raw_cs.state)
        last_state = _convert_state(raw_cs.last_state)
        container = ContainerStatus(
            name=raw_cs.name,
            ready=raw_cs.ready,
            restart_count=raw_cs.restart_count,
            image=raw_cs.image,
            state=state,
            last_state=last_state,
            init=is_init,
        )
        if is_crash_looping(container, status.phase or "Unknown", dt.datetime.now(dt.UTC)) or (
            "OOMKilled" in (state.terminated_reason, last_state.terminated_reason)
        ):
            container.log_excerpt = _fetch_previous_log(
                core, meta.namespace, meta.name, raw_cs.name
            )
        containers.append(container)

    pvc_claim_names: list[str] = []
    for volume in (pod.spec.volumes if pod.spec else None) or []:
        pvc_source = volume.persistent_volume_claim
        if pvc_source is not None and pvc_source.claim_name:
            pvc_claim_names.append(pvc_source.claim_name)

    return PodInfo(
        name=meta.name,
        namespace=meta.namespace,
        uid=meta.uid,
        phase=status.phase or "Unknown",
        node_name=pod.spec.node_name if pod.spec else None,
        labels=meta.labels or {},
        owner_kind=owner_kind,
        owner_name=owner_name,
        containers=containers,
        start_time=status.start_time,
        creation_timestamp=meta.creation_timestamp,
        pvc_claim_names=pvc_claim_names,
    )


def _convert_node(node: Any) -> NodeInfo:
    meta = node.metadata
    labels = meta.labels or {}
    conditions = {c.type: c.status for c in (node.status.conditions or [])}
    return NodeInfo(
        name=meta.name,
        uid=meta.uid,
        labels=labels,
        conditions=conditions,
        instance_type=labels.get("node.kubernetes.io/instance-type"),
        capacity=dict(node.status.capacity or {}),
        allocatable=dict(node.status.allocatable or {}),
    )


def _convert_service(svc: Any) -> ServiceInfo:
    meta = svc.metadata
    spec = svc.spec
    status = svc.status
    lb_ingress_count = 0
    lb_status = getattr(status, "load_balancer", None) if status is not None else None
    if lb_status is not None and lb_status.ingress:
        lb_ingress_count = len(lb_status.ingress)
    return ServiceInfo(
        name=meta.name,
        namespace=meta.namespace,
        type=spec.type or "ClusterIP",
        selector=spec.selector or {},
        cluster_ip=spec.cluster_ip,
        creation_timestamp=meta.creation_timestamp,
        load_balancer_ingress_count=lb_ingress_count,
        load_balancer_class=spec.load_balancer_class,
        ports=[str(v) for p in spec.ports or [] for v in (p.port, p.name) if v is not None],
    )


def _convert_endpoints(ep: Any) -> ServiceEndpointsInfo:
    count = 0
    for subset in ep.subsets or []:
        count += len(subset.addresses or [])
    return ServiceEndpointsInfo(
        name=ep.metadata.name, namespace=ep.metadata.namespace, address_count=count
    )


def _convert_pvc(pvc: Any) -> PvcInfo:
    meta = pvc.metadata
    return PvcInfo(
        name=meta.name,
        namespace=meta.namespace,
        phase=pvc.status.phase or "Unknown",
        storage_class=pvc.spec.storage_class_name,
        creation_timestamp=meta.creation_timestamp,
    )


def _is_default(meta: Any, annotation: str) -> bool:
    return bool((meta.annotations or {}).get(annotation) == "true")


def _convert_conditions(conditions: Any) -> list[ConditionInfo]:
    return [
        ConditionInfo(
            type=c.type,
            status=c.status,
            reason=c.reason,
            message=c.message,
            last_transition=getattr(c, "last_transition_time", None),
        )
        for c in conditions or []
    ]


def _pod_labels(template: Any) -> dict[str, str]:
    return (template.metadata.labels if template and template.metadata else None) or {}


def _convert_storage_class(sc: Any) -> StorageClassInfo:
    return StorageClassInfo(
        name=sc.metadata.name,
        provisioner=sc.provisioner,
        volume_binding_mode=sc.volume_binding_mode,
        is_default=_is_default(sc.metadata, "storageclass.kubernetes.io/is-default-class"),
    )


def _convert_service_account(sa: Any) -> ServiceAccountInfo:
    return ServiceAccountInfo(
        name=sa.metadata.name,
        namespace=sa.metadata.namespace,
        annotations=sa.metadata.annotations or {},
    )


def _convert_workload_containers(pod_spec: Any) -> list[WorkloadContainerInfo]:
    """Read resources.requests/limits from a workload's pod template spec (not pod
    status) so workload.noresources can roll a finding up per workload rather than
    per pod replica."""
    result: list[WorkloadContainerInfo] = []
    for c in (pod_spec.containers if pod_spec else None) or []:
        resources = getattr(c, "resources", None)
        requests = (getattr(resources, "requests", None) or {}) if resources else {}
        limits = (getattr(resources, "limits", None) or {}) if resources else {}
        result.append(
            WorkloadContainerInfo(name=c.name, has_requests=bool(requests), has_limits=bool(limits))
        )
    return result


def _convert_deployment(d: Any) -> WorkloadInfo:
    return WorkloadInfo(
        kind="Deployment",
        name=d.metadata.name,
        namespace=d.metadata.namespace,
        desired_replicas=d.spec.replicas,
        ready_replicas=d.status.ready_replicas,
        available_replicas=d.status.available_replicas,
        containers=_convert_workload_containers(d.spec.template.spec),
        pod_labels=_pod_labels(d.spec.template),
        conditions=_convert_conditions(d.status.conditions),
    )


def _convert_daemonset(d: Any) -> WorkloadInfo:
    return WorkloadInfo(
        kind="DaemonSet",
        name=d.metadata.name,
        namespace=d.metadata.namespace,
        desired_replicas=d.status.desired_number_scheduled,
        ready_replicas=d.status.number_ready,
        available_replicas=d.status.number_available,
        containers=_convert_workload_containers(d.spec.template.spec),
        pod_labels=_pod_labels(d.spec.template),
        conditions=_convert_conditions(d.status.conditions),
    )


def _convert_statefulset(d: Any) -> WorkloadInfo:
    return WorkloadInfo(
        kind="StatefulSet",
        name=d.metadata.name,
        namespace=d.metadata.namespace,
        desired_replicas=d.spec.replicas,
        ready_replicas=d.status.ready_replicas,
        available_replicas=d.status.available_replicas,
        containers=_convert_workload_containers(d.spec.template.spec),
        pod_labels=_pod_labels(d.spec.template),
        conditions=_convert_conditions(d.status.conditions),
    )


def _convert_event(ev: Any) -> EventInfo:
    inv = ev.involved_object
    return EventInfo(
        namespace=ev.metadata.namespace or "",
        reason=ev.reason or "",
        type=ev.type or "Normal",
        message=ev.message or "",
        involved_kind=inv.kind if inv else "",
        involved_name=inv.name if inv else "",
        count=ev.count or 1,
        last_timestamp=ev.last_timestamp,
    )


def _fetch_aws_auth(core: client.CoreV1Api) -> tuple[list[ConfigMapInfo], bool]:
    """Targeted fetch of the single ConfigMap checks actually need, rather than
    listing every ConfigMap cluster-wide (avoids an unbounded collection for no
    benefit, and keeps the read-only RBAC footprint minimal for this resource).
    The second value is True when the ConfigMap could not be read, so that a denied
    read is never taken for a missing ConfigMap."""
    try:
        cm = core.read_namespaced_config_map(name="aws-auth", namespace="kube-system")
        meta = cm.metadata
        if meta is None or meta.name is None or meta.namespace is None:
            return [], False
        return [ConfigMapInfo(name=meta.name, namespace=meta.namespace, data=cm.data or {})], False
    except ApiException as exc:
        if exc.status == 404:
            return [], False
        logger.warning("aws_auth_fetch_failed", status=exc.status)
        return [], True
    except Exception:
        logger.warning("aws_auth_fetch_failed_unexpected", exc_info=True)
        return [], True


def _count_cr_instances(
    custom_objects: client.CustomObjectsApi, group: str, version: str, plural: str
) -> int | None:
    """Best-effort count of custom resource instances for a given group/version/
    plural. `list_cluster_custom_object` also returns Namespaced-scope objects across
    all namespaces, so it's used unconditionally rather than branching on CRD scope.
    Any failure (RBAC-denied, API error) soft-degrades to `None` — a missing count is
    not treated as "zero instances", and never aborts the collector."""
    try:
        resp = custom_objects.list_cluster_custom_object(
            group=group, version=version, plural=plural
        )
        items = resp.get("items", []) if isinstance(resp, dict) else []
        return len(items)
    except ApiException as exc:
        logger.info(
            "cr_instance_count_failed",
            group=group,
            version=version,
            plural=plural,
            status=exc.status,
        )
        return None
    except Exception:
        logger.warning(
            "cr_instance_count_failed_unexpected",
            group=group,
            version=version,
            plural=plural,
            exc_info=True,
        )
        return None


def _convert_crd(custom_objects: client.CustomObjectsApi, crd: Any) -> CrdInfo:
    spec = crd.spec
    names = spec.names
    versions: list[CrdVersionInfo] = []
    for v in spec.versions or []:
        served = bool(v.served)
        deprecated = bool(getattr(v, "deprecated", False))
        # Only a deprecated version's finding shows the count, and listing custom
        # resources needs a permission that the chart's role does not grant.
        instance_count = (
            _count_cr_instances(custom_objects, spec.group, v.name, names.plural)
            if served and deprecated
            else None
        )
        versions.append(
            CrdVersionInfo(
                name=v.name,
                served=served,
                deprecated=deprecated,
                deprecation_warning=getattr(v, "deprecation_warning", None),
                example_instance_count=instance_count,
            )
        )
    return CrdInfo(
        name=crd.metadata.name,
        group=spec.group,
        kind=names.kind,
        plural=names.plural,
        scope=spec.scope,
        versions=versions,
    )


def _collect_crds(
    api_ext: client.ApiextensionsV1Api, custom_objects: client.CustomObjectsApi
) -> list[CrdInfo]:
    try:
        crds = _paginate(api_ext.list_custom_resource_definition)
    except ApiException as exc:
        logger.warning("crd_list_failed", status=exc.status)
        return []
    except Exception:
        logger.warning("crd_list_failed_unexpected", exc_info=True)
        return []
    return [_convert_crd(custom_objects, crd) for crd in crds]


def _karpenter_crds_present(api_ext: client.ApiextensionsV1Api) -> bool:
    try:
        api_ext.read_custom_resource_definition(name="nodepools.karpenter.sh")
        return True
    except ApiException as exc:
        if exc.status != 404:
            logger.warning("karpenter_crd_check_failed", status=exc.status)
        return False
    except Exception:
        logger.warning("karpenter_crd_check_failed_unexpected", exc_info=True)
        return False


def _k8s_version(version_api: client.VersionApi) -> str:
    try:
        v = version_api.get_code()
        return str(v.git_version or f"{v.major}.{v.minor}")
    except Exception:
        logger.warning("version_fetch_failed", exc_info=True)
        return "unknown"


def _optional_list[T](
    name: str, list_fn: Callable[..., Any], convert: Callable[[Any], T]
) -> list[T] | None:
    """None if the objects cannot be listed, for example after an upgrade that kept the
    old ClusterRole. The other checks must still run then."""
    try:
        return [convert(item) for item in _paginate(list_fn)]
    except ApiException as exc:
        logger.warning("list_failed", kind=name, status=exc.status)
    except Exception:
        logger.warning("list_failed_unexpected", kind=name, exc_info=True)
    return None


def _backend(backend: Any) -> IngressBackendInfo | None:
    service = backend.service if backend else None
    if service is None:  # a backend can point to another kind of object
        return None
    port = service.port
    value = (port.number if port.number is not None else port.name) if port else None
    return IngressBackendInfo(service=service.name, port=None if value is None else str(value))


def _convert_ingress(ing: Any) -> IngressInfo:
    meta, spec = ing.metadata, ing.spec
    raw = [spec.default_backend] + [
        path.backend for rule in spec.rules or [] if rule.http for path in rule.http.paths
    ]
    lb = ing.status.load_balancer if ing.status else None
    return IngressInfo(
        name=meta.name,
        namespace=meta.namespace,
        ingress_class=spec.ingress_class_name
        or (meta.annotations or {}).get("kubernetes.io/ingress.class"),
        backends=[b for b in map(_backend, raw) if b is not None],
        address_count=len((lb.ingress if lb else None) or []),
        creation_timestamp=meta.creation_timestamp,
    )


def _convert_ingress_class(ic: Any) -> IngressClassInfo:
    return IngressClassInfo(
        name=ic.metadata.name,
        controller=ic.spec.controller if ic.spec else None,
        is_default=_is_default(ic.metadata, "ingressclass.kubernetes.io/is-default-class"),
    )


def _convert_job(job: Any) -> JobInfo:
    meta = job.metadata
    return JobInfo(
        name=meta.name,
        namespace=meta.namespace,
        cronjob=next((o.name for o in meta.owner_references or [] if o.kind == "CronJob"), None),
        creation_timestamp=meta.creation_timestamp,
        conditions=_convert_conditions(job.status.conditions if job.status else None),
    )


def _convert_cronjob(cronjob: Any) -> CronJobInfo:
    return CronJobInfo(
        name=cronjob.metadata.name,
        namespace=cronjob.metadata.namespace,
        suspended=bool(cronjob.spec.suspend),
        schedule=cronjob.spec.schedule,
    )


def _convert_hpa(hpa: Any) -> HpaInfo:
    meta, spec, status = hpa.metadata, hpa.spec, hpa.status
    return HpaInfo(
        name=meta.name,
        namespace=meta.namespace,
        target_kind=spec.scale_target_ref.kind,
        target_name=spec.scale_target_ref.name,
        min_replicas=spec.min_replicas,
        max_replicas=spec.max_replicas,
        current_replicas=status.current_replicas if status else None,
        creation_timestamp=meta.creation_timestamp,
        conditions=_convert_conditions(status.conditions if status else None),
    )


def _convert_webhooks(configuration: Any, kind: str) -> list[WebhookInfo]:
    result = []
    for hook in configuration.webhooks or []:
        service = hook.client_config.service
        selectors = (hook.namespace_selector, hook.object_selector)
        result.append(
            WebhookInfo(
                configuration=configuration.metadata.name,
                kind=kind,
                name=hook.name,
                failure_policy=hook.failure_policy or "Fail",
                service_namespace=service.namespace if service else None,
                service_name=service.name if service else None,
                resources=sorted({r for rule in hook.rules or [] for r in rule.resources or []}),
                namespace_selected=any(
                    s is not None and (s.match_labels or s.match_expressions) for s in selectors
                ),
            )
        )
    return result


def _collect_webhooks(admission: client.AdmissionregistrationV1Api) -> list[WebhookInfo] | None:
    validating = _optional_list(
        "validatingwebhookconfigurations",
        admission.list_validating_webhook_configuration,
        lambda c: _convert_webhooks(c, "ValidatingWebhookConfiguration"),
    )
    mutating = _optional_list(
        "mutatingwebhookconfigurations",
        admission.list_mutating_webhook_configuration,
        lambda c: _convert_webhooks(c, "MutatingWebhookConfiguration"),
    )
    if validating is None or mutating is None:
        return None
    return [hook for hooks in validating + mutating for hook in hooks]


def collect_cluster_snapshot() -> ClusterSnapshot:
    """Sync, blocking collector entry point. Call via run_in_threadpool from async
    code (see runner.py)."""
    _ensure_config_loaded()

    core = client.CoreV1Api()
    apps = client.AppsV1Api()
    storage = client.StorageV1Api()
    api_ext = client.ApiextensionsV1Api()
    custom_objects = client.CustomObjectsApi()
    version_api = client.VersionApi()

    nodes = [_convert_node(n) for n in _paginate(core.list_node)]
    pods = [_convert_pod(core, p) for p in _paginate(core.list_pod_for_all_namespaces)]
    services = [_convert_service(s) for s in _paginate(core.list_service_for_all_namespaces)]
    endpoints = [_convert_endpoints(e) for e in _paginate(core.list_endpoints_for_all_namespaces)]
    pvcs = [
        _convert_pvc(p) for p in _paginate(core.list_persistent_volume_claim_for_all_namespaces)
    ]
    storage_classes = [_convert_storage_class(s) for s in _paginate(storage.list_storage_class)]
    configmaps, aws_auth_unreadable = _fetch_aws_auth(core)
    networking = client.NetworkingV1Api()
    batch = client.BatchV1Api()
    service_accounts = [
        _convert_service_account(sa)
        for sa in _paginate(core.list_service_account_for_all_namespaces)
    ]
    workloads = (
        [_convert_deployment(d) for d in _paginate(apps.list_deployment_for_all_namespaces)]
        + [_convert_daemonset(d) for d in _paginate(apps.list_daemon_set_for_all_namespaces)]
        + [_convert_statefulset(d) for d in _paginate(apps.list_stateful_set_for_all_namespaces)]
    )
    events = [_convert_event(e) for e in _paginate(core.list_event_for_all_namespaces)]
    crds = _collect_crds(api_ext, custom_objects)

    return ClusterSnapshot(
        k8s_version=_k8s_version(version_api),
        nodes=nodes,
        pods=pods,
        services=services,
        endpoints=endpoints,
        pvcs=pvcs,
        storage_classes=storage_classes,
        configmaps=configmaps,
        service_accounts=service_accounts,
        workloads=workloads,
        events=events,
        crds=crds,
        karpenter_crds_present=_karpenter_crds_present(api_ext),
        aws_auth_unreadable=aws_auth_unreadable,
        ingresses=_optional_list(
            "ingresses", networking.list_ingress_for_all_namespaces, _convert_ingress
        ),
        ingress_classes=_optional_list(
            "ingressclasses", networking.list_ingress_class, _convert_ingress_class
        ),
        jobs=_optional_list("jobs", batch.list_job_for_all_namespaces, _convert_job),
        cronjobs=_optional_list(
            "cronjobs", batch.list_cron_job_for_all_namespaces, _convert_cronjob
        ),
        hpas=_optional_list(
            "horizontalpodautoscalers",
            client.AutoscalingV2Api().list_horizontal_pod_autoscaler_for_all_namespaces,
            _convert_hpa,
        ),
        webhooks=_collect_webhooks(client.AdmissionregistrationV1Api()),
        collected_at=dt.datetime.now(dt.UTC),
    )
