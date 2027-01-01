from __future__ import annotations

from datetime import UTC, datetime

import pytest
from helpers import load_cluster_snapshot

from eksplain.checks.base import Snapshot
from eksplain.checks.eks_auth import check
from eksplain.collectors.aws_snapshot import AwsSnapshot, EksClusterInfo, NodegroupInfo
from eksplain.collectors.k8s_snapshot import ClusterSnapshot, ConfigMapInfo
from eksplain.models import Severity

_NODEGROUP_ROLE_ARN = "arn:aws:iam::123456789012:role/eksplain-demo-nodegroup-role"


def _aws_snapshot(nodegroup_status: str = "ACTIVE") -> AwsSnapshot:
    return AwsSnapshot(
        cluster=EksClusterInfo(
            name="demo",
            version="1.27",
            status="ACTIVE",
            arn="arn:aws:eks:us-east-1:123456789012:cluster/demo",
        ),
        nodegroups=[
            NodegroupInfo(
                name="ng-standard-1", status=nodegroup_status, role_arn=_NODEGROUP_ROLE_ARN
            )
        ],
        collected_at=datetime.now(UTC),
    )


def test_missing_maproles_entry_detected() -> None:
    cluster = load_cluster_snapshot("eks_auth_positive")
    findings = check.run(Snapshot(cluster=cluster, aws=_aws_snapshot()))

    assert len(findings) == 1
    finding = findings[0]
    assert finding.resource.kind == "ConfigMap"
    assert finding.resource.namespace == "kube-system"
    assert finding.resource.name == "aws-auth"
    assert finding.severity == Severity.CRITICAL
    assert _NODEGROUP_ROLE_ARN in finding.evidence["missing_role_arns"]


def test_correctly_mapped_role_not_flagged() -> None:
    cluster = load_cluster_snapshot("eks_auth_clean")
    findings = check.run(Snapshot(cluster=cluster, aws=_aws_snapshot()))

    assert findings == []


def test_missing_configmap_detected() -> None:
    cluster = ClusterSnapshot(k8s_version="v1.27.0", collected_at=datetime.now(UTC), configmaps=[])
    findings = check.run(Snapshot(cluster=cluster, aws=_aws_snapshot()))

    assert len(findings) == 1
    assert "missing entirely" in findings[0].probable_cause


def test_malformed_maproles_detected() -> None:
    cluster = ClusterSnapshot(
        k8s_version="v1.27.0",
        collected_at=datetime.now(UTC),
        configmaps=[
            ConfigMapInfo(
                name="aws-auth", namespace="kube-system", data={"mapRoles": "not-a-list: true"}
            )
        ],
    )
    findings = check.run(Snapshot(cluster=cluster, aws=_aws_snapshot()))

    assert len(findings) == 1
    assert "parse_error" in findings[0].evidence


def test_nonactive_nodegroup_skipped_from_cross_check() -> None:
    """A nodegroup that isn't ACTIVE shouldn't make eks.auth fire on its own — that's
    eks.nodegroup's concern."""
    cluster = load_cluster_snapshot("eks_auth_positive")
    findings = check.run(Snapshot(cluster=cluster, aws=_aws_snapshot(nodegroup_status="CREATING")))

    assert findings == []


@pytest.mark.parametrize("mode", ["API", "API_AND_CONFIG_MAP"])
def test_missing_configmap_is_fine_with_access_entries(mode: str) -> None:
    cluster = ClusterSnapshot(k8s_version="v1.34.0", collected_at=datetime.now(UTC))
    aws = _aws_snapshot()
    assert aws.cluster
    aws.cluster.authentication_mode = mode

    assert check.run(Snapshot(cluster=cluster, aws=aws)) == []


def test_unreadable_configmap_is_not_reported_as_missing() -> None:
    cluster = ClusterSnapshot(
        k8s_version="v1.34.0", collected_at=datetime.now(UTC), aws_auth_unreadable=True
    )

    assert check.run(Snapshot(cluster=cluster, aws=_aws_snapshot())) == []
