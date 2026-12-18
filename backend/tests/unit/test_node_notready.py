from __future__ import annotations

from helpers import load_cluster_snapshot

from eksplain.checks.base import Snapshot
from eksplain.checks.node_notready import check
from eksplain.models import Severity


def test_notready_and_pressure_detected_positive_fixture() -> None:
    cluster = load_cluster_snapshot("node_notready_positive")
    findings = check.run(Snapshot(cluster=cluster))

    assert len(findings) == 2
    by_name = {f.resource.name: f for f in findings}
    assert by_name["node-notready-1"].severity == Severity.CRITICAL
    assert by_name["node-pressure-1"].evidence["pressure_conditions"] == {"MemoryPressure": "True"}


def test_healthy_node_not_flagged() -> None:
    cluster = load_cluster_snapshot("node_notready_clean")
    findings = check.run(Snapshot(cluster=cluster))

    assert findings == []
