from __future__ import annotations

from helpers import load_aws_snapshot, load_cluster_snapshot

from eksplain.checks.base import Snapshot
from eksplain.checks.eks_cni_ip_exhaustion import check
from eksplain.collectors.k8s_snapshot import ClusterSnapshot, EventInfo
from eksplain.models import Severity


def test_low_available_ip_subnet_detected() -> None:
    aws = load_aws_snapshot("eks_cni_ip_exhaustion_subnet_positive_aws")
    cluster = load_cluster_snapshot("eks_cni_ip_exhaustion_maxpods_clean")
    findings = check.run(Snapshot(cluster=cluster, aws=aws))

    assert len(findings) == 1
    finding = findings[0]
    assert finding.resource.kind == "Subnet"
    assert finding.resource.name == "subnet-mock-c"
    assert finding.severity == Severity.HIGH
    assert finding.evidence["available_ip_address_count"] == 11


def test_ample_available_ip_subnet_not_flagged() -> None:
    aws = load_aws_snapshot("eks_cni_ip_exhaustion_subnet_clean_aws")
    cluster = load_cluster_snapshot("eks_cni_ip_exhaustion_maxpods_clean")
    findings = check.run(Snapshot(cluster=cluster, aws=aws))

    assert findings == []


def _with_sandbox_event(message: str, phase: str = "Pending") -> ClusterSnapshot:
    cluster = load_cluster_snapshot("eks_cni_ip_exhaustion_maxpods_clean")
    pod = next(p for p in cluster.pods if p.node_name)
    pod.phase = phase
    cluster.events.append(
        EventInfo(
            namespace=pod.namespace,
            reason="FailedCreatePodSandBox",
            type="Warning",
            message=message,
            involved_kind="Pod",
            involved_name=pod.name,
        )
    )
    return cluster


_REFUSED = "plugin type=aws-cni failed (add): add cmd: failed to assign an IP address to container"


def test_cni_refusing_an_address_detected() -> None:
    findings = check.run(Snapshot(cluster=_with_sandbox_event(_REFUSED), aws=None))

    assert len(findings) == 1
    assert findings[0].resource.kind == "Node"
    assert len(findings[0].evidence["waiting_pods"]) == 1


def test_old_event_of_a_running_pod_not_flagged() -> None:
    cluster = _with_sandbox_event(_REFUSED, phase="Running")

    assert check.run(Snapshot(cluster=cluster, aws=None)) == []


def test_other_sandbox_failures_not_flagged() -> None:
    cluster = _with_sandbox_event("failed to set up sandbox: out of memory")

    assert check.run(Snapshot(cluster=cluster, aws=None)) == []


def test_many_pods_on_a_node_not_flagged() -> None:
    """With prefix delegation or custom max-pods a node may run far more pods than the
    instance type's address count suggests."""
    cluster = load_cluster_snapshot("eks_cni_ip_exhaustion_maxpods_positive")

    assert check.run(Snapshot(cluster=cluster, aws=None)) == []
