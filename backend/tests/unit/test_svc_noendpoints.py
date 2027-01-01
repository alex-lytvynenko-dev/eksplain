from __future__ import annotations

from datetime import timedelta

from helpers import NOW, load_cluster_snapshot, snapshot_of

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


def _service(age_s: int) -> dict[str, object]:
    return {
        "name": "web",
        "namespace": "shop",
        "type": "ClusterIP",
        "selector": {"app": "web"},
        "creation_timestamp": NOW - timedelta(seconds=age_s),
    }


def test_new_service_has_a_grace_period() -> None:
    assert check.run(snapshot_of(services=[_service(5)])) == []
    assert len(check.run(snapshot_of(services=[_service(600)]))) == 1


def test_workload_scaled_to_zero_on_purpose_not_flagged() -> None:
    workload = {
        "kind": "Deployment",
        "name": "web",
        "namespace": "shop",
        "desired_replicas": 0,
        "pod_labels": {"app": "web", "tier": "front"},
    }

    assert check.run(snapshot_of(services=[_service(600)], workloads=[workload])) == []
