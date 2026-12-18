from __future__ import annotations

from helpers import load_cluster_snapshot

from eksplain.checks.base import Snapshot
from eksplain.checks.svc_noendpoints import check
from eksplain.models import Severity


def test_service_with_no_matching_pods_detected() -> None:
    cluster = load_cluster_snapshot("svc_noendpoints_positive")
    findings = check.run(Snapshot(cluster=cluster))

    assert len(findings) == 1
    finding = findings[0]
    assert finding.check_id == "svc.noendpoints"
    assert finding.severity == Severity.HIGH
    assert finding.resource.name == "orphan-svc"


def test_healthy_and_headless_services_not_flagged() -> None:
    cluster = load_cluster_snapshot("svc_noendpoints_clean")
    findings = check.run(Snapshot(cluster=cluster))

    assert findings == []
