from __future__ import annotations

from helpers import load_cluster_snapshot

from kdiag.checks.base import Snapshot
from kdiag.checks.pod_probes import check
from kdiag.models import Severity


def test_probes_detected_positive_fixture() -> None:
    cluster = load_cluster_snapshot("pod_probes_positive")
    findings = check.run(Snapshot(cluster=cluster))

    assert len(findings) == 1
    finding = findings[0]
    assert finding.check_id == "pod.probes"
    assert finding.severity == Severity.MEDIUM
    assert finding.resource.name == "flaky-probe-pod"


def test_restart_without_liveness_event_and_low_restart_count_not_flagged() -> None:
    """A pod with restarts but no Unhealthy/liveness event (likely a crash already
    covered by pod.crashloop) and a pod with a liveness event but restart_count below
    the threshold must not be flagged."""
    cluster = load_cluster_snapshot("pod_probes_clean")
    findings = check.run(Snapshot(cluster=cluster))

    assert findings == []
