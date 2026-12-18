from __future__ import annotations

from helpers import load_cluster_snapshot

from kdiag.checks.base import Snapshot
from kdiag.checks.pod_pending_scheduling import check
from kdiag.models import Severity


def test_taint_and_unclassified_failures_detected_positive_fixture() -> None:
    cluster = load_cluster_snapshot("pod_pending_scheduling_positive")
    findings = check.run(Snapshot(cluster=cluster))

    assert len(findings) == 2
    by_name = {f.resource.name: f for f in findings}

    tainted = by_name["tainted-pod-pending"]
    assert tainted.check_id == "pod.pending.scheduling"
    assert tainted.severity == Severity.MEDIUM
    assert tainted.evidence["classified"] is True

    unclassified = by_name["unclassified-pod-pending"]
    assert unclassified.evidence["classified"] is False
    assert "unclassified_event_messages" in unclassified.evidence


def test_insufficient_resources_pod_is_not_flagged_here() -> None:
    """A Pending pod whose FailedScheduling event is about Insufficient cpu/memory
    belongs to the sibling check (pod.pending.resources) and must not double-fire
    here (DECISIONS D16)."""
    cluster = load_cluster_snapshot("pod_pending_resources_positive")
    findings = check.run(Snapshot(cluster=cluster))

    assert findings == []
