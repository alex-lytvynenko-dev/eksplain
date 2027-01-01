from __future__ import annotations

from datetime import UTC, datetime

from helpers import load_cluster_snapshot

from eksplain.checks.base import Snapshot
from eksplain.checks.eks_irsa import check
from eksplain.collectors.aws_snapshot import AwsSnapshot, EksClusterInfo, IamRoleInfo
from eksplain.models import Severity

_MISSING_ROLE_ARN = "arn:aws:iam::123456789012:role/eksplain-demo-missing-role"
_GOOD_ROLE_ARN = "arn:aws:iam::123456789012:role/eksplain-demo-good-role"


def test_missing_role_detected() -> None:
    cluster = load_cluster_snapshot("eks_irsa_positive")
    aws = AwsSnapshot(
        iam_roles={_MISSING_ROLE_ARN: IamRoleInfo(arn=_MISSING_ROLE_ARN, exists=False)},
        collected_at=datetime.now(UTC),
    )
    findings = check.run(Snapshot(cluster=cluster, aws=aws))

    assert len(findings) == 1
    finding = findings[0]
    assert finding.resource.kind == "ServiceAccount"
    assert finding.resource.namespace == "default"
    assert finding.resource.name == "bad-irsa-sa"
    assert finding.severity == Severity.HIGH
    assert finding.evidence["role_arn"] == _MISSING_ROLE_ARN


def test_existing_role_not_flagged() -> None:
    cluster = load_cluster_snapshot("eks_irsa_clean")
    aws = AwsSnapshot(
        iam_roles={_GOOD_ROLE_ARN: IamRoleInfo(arn=_GOOD_ROLE_ARN, exists=True)},
        collected_at=datetime.now(UTC),
    )
    findings = check.run(Snapshot(cluster=cluster, aws=aws))

    assert findings == []


def test_role_not_looked_up_soft_degrades_to_no_finding() -> None:
    """If the role ARN wasn't in AwsSnapshot.iam_roles for any reason, this must not
    be treated as 'missing' — it's a soft-degrade, not a false positive."""
    cluster = load_cluster_snapshot("eks_irsa_positive")
    aws = AwsSnapshot(iam_roles={}, collected_at=datetime.now(UTC))
    findings = check.run(Snapshot(cluster=cluster, aws=aws))

    assert findings == []


def test_no_aws_snapshot_soft_degrades_to_no_findings() -> None:
    cluster = load_cluster_snapshot("eks_irsa_positive")
    findings = check.run(Snapshot(cluster=cluster, aws=None))

    assert findings == []


def test_role_of_another_account_is_not_judged() -> None:
    cluster = load_cluster_snapshot("eks_irsa_positive")
    aws = AwsSnapshot(
        cluster=EksClusterInfo(
            name="demo",
            version="1.34",
            status="ACTIVE",
            arn="arn:aws:eks:us-east-1:999999999999:cluster/demo",
        ),
        iam_roles={_MISSING_ROLE_ARN: IamRoleInfo(arn=_MISSING_ROLE_ARN, exists=False)},
        collected_at=datetime.now(UTC),
    )

    assert check.run(Snapshot(cluster=cluster, aws=aws)) == []
