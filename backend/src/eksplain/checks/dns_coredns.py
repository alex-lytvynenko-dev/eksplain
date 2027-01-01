"""dns.coredns — detects an unhealthy kube-system CoreDNS deployment.

Detection: kube-system `coredns` Deployment `status.availableReplicas == 0` (or the
Deployment is entirely absent, which is equally fatal to cluster DNS), OR any
coredns pod (matched by label `k8s-app=kube-dns`, falling back to a `coredns-` name
prefix for non-standard label setups) is in CrashLoopBackOff.
"""

from __future__ import annotations

from datetime import UTC, datetime

from eksplain.checks.base import Snapshot
from eksplain.collectors.k8s_snapshot import PodInfo, is_crash_looping
from eksplain.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "dns.coredns"
DOCS_LINK = "docs/checks.md#dnscoredns"
_NAMESPACE = "kube-system"
_NAME = "coredns"


def _is_coredns_pod(pod: PodInfo) -> bool:
    if pod.namespace != _NAMESPACE:
        return False
    return pod.labels.get("k8s-app") == "kube-dns" or pod.name.startswith(f"{_NAME}-")


def _all_auto_mode(snapshot: Snapshot) -> bool:
    """EKS Auto Mode nodes run CoreDNS as a system service, so no Deployment is needed."""
    labels = [n.labels.get("eks.amazonaws.com/compute-type") for n in snapshot.cluster.nodes]
    if labels:
        return all(label == "auto" for label in labels)
    aws = snapshot.aws
    return bool(aws and aws.cluster and aws.cluster.auto_mode)


class DnsCorednsCheck:
    id = CHECK_ID
    title = "CoreDNS unhealthy"
    category = Category.NETWORKING

    def run(self, snapshot: Snapshot) -> list[Finding]:
        if _all_auto_mode(snapshot):
            return []
        coredns_deployments = [
            w
            for w in snapshot.cluster.workloads
            if w.kind == "Deployment" and w.namespace == _NAMESPACE and w.name == _NAME
        ]
        coredns_pods = [p for p in snapshot.cluster.pods if _is_coredns_pod(p)]
        crashlooping_pods = [
            pod.name
            for pod in coredns_pods
            for container in pod.containers
            if is_crash_looping(container, pod.phase, snapshot.cluster.collected_at)
        ]

        unhealthy = False
        evidence: dict[str, object] = {}
        if coredns_deployments:
            deployment = coredns_deployments[0]
            evidence["deployment_present"] = True
            evidence["available_replicas"] = deployment.available_replicas
            evidence["desired_replicas"] = deployment.desired_replicas
            if (deployment.available_replicas or 0) == 0:
                unhealthy = True
        else:
            evidence["deployment_present"] = False
            unhealthy = True

        if crashlooping_pods:
            unhealthy = True
            evidence["crashlooping_pods"] = crashlooping_pods

        if not unhealthy:
            return []

        resource = ResourceRef(kind="Deployment", namespace=_NAMESPACE, name=_NAME)
        return [
            Finding(
                id=Finding.make_id(CHECK_ID, resource),
                check_id=CHECK_ID,
                title=self.title,
                severity=Severity.CRITICAL,
                category=self.category,
                resource=resource,
                evidence=evidence,
                probable_cause=(
                    "kube-system/coredns has no available replicas (or is missing entirely), or "
                    "its pods are crash-looping — in-cluster DNS resolution is broken or degraded."
                ),
                remediation=(
                    "Check `kubectl -n kube-system get deploy coredns` and `kubectl -n "
                    "kube-system logs -l k8s-app=kube-dns --previous` for the crash reason. "
                    "Common causes: a bad Corefile ConfigMap, resource limits too low, or the "
                    "deployment scaled to 0."
                ),
                docs_link=DOCS_LINK,
                timestamp=datetime.now(UTC),
            )
        ]


check = DnsCorednsCheck()
