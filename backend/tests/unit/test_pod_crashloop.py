from __future__ import annotations

from helpers import load_cluster_snapshot

from eksplain.checks.base import Snapshot
from eksplain.checks.pod_crashloop import check
from eksplain.models import Severity


def test_crashloop_detected_positive_fixture() -> None:
    cluster = load_cluster_snapshot("pod_crashloop_positive")
    findings = check.run(Snapshot(cluster=cluster))

    assert len(findings) == 1
    finding = findings[0]
    assert finding.check_id == "pod.crashloop"
    assert finding.severity == Severity.HIGH
    assert finding.resource.kind == "Pod"
    assert finding.resource.name == "flaky-app-abc123"
    assert finding.resource.namespace == "default"
    assert finding.evidence["restart_count"] == 7
    assert finding.evidence["last_exit_code"] == 1
    assert finding.evidence["log_excerpt"] == "panic: boom\nexit status 1"


def test_crashloop_clean_fixture_has_no_findings() -> None:
    cluster = load_cluster_snapshot("pod_crashloop_clean")
    findings = check.run(Snapshot(cluster=cluster))

    assert findings == []
