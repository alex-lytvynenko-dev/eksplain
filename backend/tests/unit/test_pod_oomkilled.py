from __future__ import annotations

from helpers import load_cluster_snapshot

from eksplain.checks.base import Snapshot
from eksplain.checks.pod_oomkilled import check
from eksplain.models import Severity


def test_oomkilled_detected_positive_fixture() -> None:
    cluster = load_cluster_snapshot("pod_oomkilled_positive")
    findings = check.run(Snapshot(cluster=cluster))

    assert len(findings) == 1
    finding = findings[0]
    assert finding.check_id == "pod.oomkilled"
    assert finding.severity == Severity.HIGH
    assert finding.resource.name == "memory-hog-xyz789"
    assert finding.evidence["exit_code"] == 137
    assert finding.evidence["container"] == "main"


def test_oomkilled_clean_fixture_has_no_findings() -> None:
    cluster = load_cluster_snapshot("pod_oomkilled_clean")
    findings = check.run(Snapshot(cluster=cluster))

    assert findings == []
