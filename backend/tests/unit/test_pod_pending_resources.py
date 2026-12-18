from __future__ import annotations

from helpers import load_cluster_snapshot

from eksplain.checks.base import Snapshot
from eksplain.checks.pod_pending_resources import check
from eksplain.models import Severity


def test_pending_resources_detected_positive_fixture() -> None:
    cluster = load_cluster_snapshot("pod_pending_resources_positive")
    findings = check.run(Snapshot(cluster=cluster))

    assert len(findings) == 1
    finding = findings[0]
    assert finding.check_id == "pod.pending.resources"
    assert finding.severity == Severity.MEDIUM
    assert finding.resource.name == "big-pod-pending"
    assert "Insufficient cpu" in finding.evidence["event_messages"][0]


def test_pending_for_other_reasons_is_not_flagged() -> None:
    """A Pending pod whose FailedScheduling event is about taints, not resources,
    must not be flagged by this check (that is the sibling
    check, pod.pending.scheduling)."""
    cluster = load_cluster_snapshot("pod_pending_resources_clean")
    findings = check.run(Snapshot(cluster=cluster))

    assert findings == []
