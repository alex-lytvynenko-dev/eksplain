from __future__ import annotations

from helpers import load_cluster_snapshot, snapshot_of

from eksplain.checks.base import Snapshot
from eksplain.checks.dns_coredns import check
from eksplain.models import Severity


def test_coredns_unavailable_detected_positive_fixture() -> None:
    cluster = load_cluster_snapshot("dns_coredns_positive")
    findings = check.run(Snapshot(cluster=cluster))

    assert len(findings) == 1
    finding = findings[0]
    assert finding.check_id == "dns.coredns"
    assert finding.severity == Severity.CRITICAL
    assert finding.resource.namespace == "kube-system"
    assert finding.evidence["available_replicas"] == 0


def test_healthy_coredns_not_flagged() -> None:
    cluster = load_cluster_snapshot("dns_coredns_clean")
    findings = check.run(Snapshot(cluster=cluster))

    assert findings == []


def test_auto_mode_needs_no_coredns_deployment() -> None:
    auto = {"name": "n", "labels": {"eks.amazonaws.com/compute-type": "auto"}}

    assert check.run(snapshot_of(nodes=[auto])) == []
    assert len(check.run(snapshot_of(nodes=[auto, {"name": "other"}]))) == 1
