from __future__ import annotations

from datetime import UTC, datetime

import pytest
from helpers import load_cluster_snapshot

from eksplain.checks.base import Snapshot
from eksplain.checks.eks_nodegroup import check
from eksplain.collectors.aws_snapshot import AwsSnapshot, NodegroupInfo
from eksplain.models import Severity

_ROLE_ARN = "arn:aws:iam::123456789012:role/eksplain-demo-nodegroup-role"


def _aws_snapshot(statuses: list[str]) -> AwsSnapshot:
    names = ["ng-standard-1", "ng-spot-1"]
    return AwsSnapshot(
        nodegroups=[
            NodegroupInfo(name=name, status=status, role_arn=_ROLE_ARN)
            for name, status in zip(names, statuses, strict=True)
        ],
        collected_at=datetime.now(UTC),
    )


def test_node_label_not_matching_any_nodegroup_detected() -> None:
    cluster = load_cluster_snapshot("eks_nodegroup_positive")
    findings = check.run(Snapshot(cluster=cluster, aws=_aws_snapshot(["ACTIVE", "ACTIVE"])))

    assert len(findings) == 1
    finding = findings[0]
    assert finding.resource.kind == "Node"
    assert finding.resource.name == "node-1"
    assert finding.severity == Severity.MEDIUM
    assert finding.evidence["node_nodegroup_label"] == "ng-ghost-nonexistent"


def test_node_label_matching_known_nodegroup_not_flagged() -> None:
    cluster = load_cluster_snapshot("eks_nodegroup_clean")
    findings = check.run(Snapshot(cluster=cluster, aws=_aws_snapshot(["ACTIVE", "ACTIVE"])))

    assert findings == []


def test_nonactive_nodegroup_status_detected() -> None:
    cluster = load_cluster_snapshot("eks_nodegroup_clean")
    findings = check.run(Snapshot(cluster=cluster, aws=_aws_snapshot(["DEGRADED", "ACTIVE"])))

    assert len(findings) == 1
    finding = findings[0]
    assert finding.resource.kind == "EksNodegroup"
    assert finding.resource.name == "ng-standard-1"
    assert finding.evidence["status"] == "DEGRADED"


@pytest.mark.parametrize("status", ["CREATING", "UPDATING", "DELETING"])
def test_nodegroup_work_in_progress_not_flagged(status: str) -> None:
    cluster = load_cluster_snapshot("eks_nodegroup_clean")

    assert check.run(Snapshot(cluster=cluster, aws=_aws_snapshot([status, "ACTIVE"]))) == []


def test_health_issue_of_an_active_nodegroup_detected() -> None:
    cluster = load_cluster_snapshot("eks_nodegroup_clean")
    aws = _aws_snapshot(["ACTIVE", "ACTIVE"])
    aws.nodegroups[0].health_issues = ["AsgInstanceLaunchFailures: no capacity"]
    findings = check.run(Snapshot(cluster=cluster, aws=aws))

    assert [f.resource.name for f in findings] == ["ng-standard-1"]
    assert "no capacity" in findings[0].probable_cause


def test_no_aws_snapshot_soft_degrades_to_no_findings() -> None:
    cluster = load_cluster_snapshot("eks_nodegroup_positive")
    findings = check.run(Snapshot(cluster=cluster, aws=None))

    assert findings == []
