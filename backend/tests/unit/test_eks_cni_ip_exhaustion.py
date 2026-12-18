from __future__ import annotations

from helpers import load_aws_snapshot, load_cluster_snapshot

from eksplain.checks.base import Snapshot
from eksplain.checks.eks_cni_ip_exhaustion import check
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


def test_pods_exceeding_instance_type_max_pods_detected() -> None:
    cluster = load_cluster_snapshot("eks_cni_ip_exhaustion_maxpods_positive")
    findings = check.run(Snapshot(cluster=cluster, aws=None))

    assert len(findings) == 1
    finding = findings[0]
    assert finding.resource.kind == "Node"
    assert finding.resource.name == "node-1"
    assert finding.evidence["instance_type"] == "m5.large"
    assert finding.evidence["pod_count"] == 32
    assert finding.evidence["max_pods"] == 29


def test_pods_within_max_pods_not_flagged() -> None:
    cluster = load_cluster_snapshot("eks_cni_ip_exhaustion_maxpods_clean")
    findings = check.run(Snapshot(cluster=cluster, aws=None))

    assert findings == []
