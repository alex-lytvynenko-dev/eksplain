from __future__ import annotations

from datetime import UTC, datetime

from helpers import load_aws_snapshot

from eksplain.checks.base import Snapshot
from eksplain.checks.eks_version import check
from eksplain.collectors.k8s_snapshot import ClusterSnapshot
from eksplain.models import Severity

_EMPTY_CLUSTER = ClusterSnapshot(k8s_version="v1.27.0", collected_at=datetime.now(UTC))


def test_past_support_cluster_and_incompatible_addon_detected() -> None:
    aws = load_aws_snapshot("eks_version_positive_aws")
    findings = check.run(Snapshot(cluster=_EMPTY_CLUSTER, aws=aws))

    assert len(findings) == 2
    cluster_finding = next(f for f in findings if f.resource.kind == "EksCluster")
    assert cluster_finding.severity == Severity.HIGH
    assert cluster_finding.evidence["past_standard_support"] is True

    addon_finding = next(f for f in findings if f.resource.kind == "EksAddon")
    assert addon_finding.severity == Severity.HIGH
    assert addon_finding.evidence["addon"] == "vpc-cni"
    # coredns/kube-proxy are seeded at versions >= the compat-table minimum, so only
    # vpc-cni should be flagged.
    assert all(f.evidence.get("addon") != "coredns" for f in findings)
    assert all(f.evidence.get("addon") != "kube-proxy" for f in findings)


def test_unlisted_cluster_version_not_flagged() -> None:
    aws = load_aws_snapshot("eks_version_clean_aws")
    findings = check.run(Snapshot(cluster=_EMPTY_CLUSTER, aws=aws))

    assert findings == []


def test_no_aws_snapshot_soft_degrades_to_no_findings() -> None:
    findings = check.run(Snapshot(cluster=_EMPTY_CLUSTER, aws=None))
    assert findings == []
