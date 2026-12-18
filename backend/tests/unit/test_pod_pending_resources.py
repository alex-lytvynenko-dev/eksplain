from __future__ import annotations

from helpers import load_cluster_snapshot

from kdiag.checks.base import Snapshot
from kdiag.checks.pod_pending_resources import check
from kdiag.models import Severity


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
    must not be flagged by this check (Phase 3 adds the taint/affinity sibling
    check, pod.pending.scheduling — out of scope here)."""
    cluster = load_cluster_snapshot("pod_pending_resources_clean")
    findings = check.run(Snapshot(cluster=cluster))

    assert findings == []
