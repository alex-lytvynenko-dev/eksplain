"""Which findings are one thing to fix. The dashboard joins them the same way
(frontend/src/lib/problems.ts), and the health score counts them once."""

from __future__ import annotations

import re

from eksplain.collectors.k8s_snapshot import ClusterSnapshot, PodInfo
from eksplain.models import Finding

# One cause for the whole cluster, however many objects it affects.
CLUSTER_WIDE = {"workload.noresources", "eks.ebs_csi"}


def workload_of(pod: PodInfo) -> tuple[str, str]:
    """Kind and name of the workload a pod belongs to. Kubernetes links a pod only to its
    direct owner: a Deployment's ReplicaSet is named `<deployment>-<hash>` and a CronJob's
    Job `<cronjob>-<minutes>`, so strip that suffix."""
    if not pod.owner_name or not pod.owner_kind:
        return "Pod", pod.name
    if pod.owner_kind == "ReplicaSet":
        name = re.sub(r"-[a-z0-9]{5,10}$", "", pod.owner_name)
        return ("Deployment", name) if name != pod.owner_name else ("ReplicaSet", name)
    if pod.owner_kind == "Job":
        name = re.sub(r"-\d{8,10}$", "", pod.owner_name)
        return ("CronJob", name) if name != pod.owner_name else ("Job", name)
    return pod.owner_kind, pod.owner_name


def assign_problems(findings: list[Finding], cluster: ClusterSnapshot) -> None:
    """Sets `problem` on each finding: its check and workload."""
    workloads = {(p.namespace, p.name): workload_of(p) for p in cluster.pods}
    for finding in findings:
        resource = finding.resource
        if finding.check_id in CLUSTER_WIDE:
            finding.problem = finding.check_id
            continue
        kind, name = resource.kind, resource.name
        if kind == "Pod":
            kind, name = workloads.get((resource.namespace or "", name), (kind, name))
        finding.problem = f"{finding.check_id}|{resource.namespace}|{kind}|{name}"
