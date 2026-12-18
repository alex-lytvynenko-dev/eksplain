from __future__ import annotations

from helpers import load_cluster_snapshot

from eksplain.checks.base import Snapshot
from eksplain.checks.workload_noresources import check
from eksplain.models import Severity


def test_workload_missing_both_requests_and_limits_detected_once_per_workload() -> None:
    cluster = load_cluster_snapshot("workload_noresources_positive")
    findings = check.run(Snapshot(cluster=cluster))

    # One Finding per workload, not per pod replica, even though desired_replicas=5.
    assert len(findings) == 1
    finding = findings[0]
    assert finding.check_id == "workload.noresources"
    assert finding.severity == Severity.LOW
    assert finding.resource.name == "no-resources-deploy"
    assert finding.evidence["containers_missing_resources"] == ["main"]


def test_workload_with_only_one_of_requests_or_limits_not_flagged() -> None:
    """A container missing only limits (but has requests) does not count as
    'missing BOTH' and must not be flagged."""
    cluster = load_cluster_snapshot("workload_noresources_clean")
    findings = check.run(Snapshot(cluster=cluster))

    assert findings == []
