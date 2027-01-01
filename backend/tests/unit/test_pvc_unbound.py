from __future__ import annotations

from datetime import timedelta

from helpers import NOW, load_cluster_snapshot, snapshot_of

from eksplain.checks.base import Snapshot
from eksplain.checks.pvc_unbound import check
from eksplain.models import Severity


def test_immediate_mode_pending_past_grace_period_detected() -> None:
    cluster = load_cluster_snapshot("pvc_unbound_positive")
    findings = check.run(Snapshot(cluster=cluster))

    assert len(findings) == 1
    finding = findings[0]
    assert finding.check_id == "pvc.unbound"
    assert finding.severity == Severity.HIGH
    assert finding.resource.name == "broken-pvc"
    assert finding.evidence["volume_binding_mode"] == "Immediate"


def test_wait_for_first_consumer_with_pending_consumer_detected() -> None:
    cluster = load_cluster_snapshot("pvc_unbound_wfc_positive")
    findings = check.run(Snapshot(cluster=cluster))

    assert len(findings) == 1
    finding = findings[0]
    assert finding.resource.name == "wfc-pvc"
    assert finding.evidence["pending_consumer_pod"] == "consumer-pod"


def test_clean_cases_not_flagged() -> None:
    """WaitForFirstConsumer with no consumer pod, ebs.csi.aws.com provisioner (left
    to eks.ebs_csi), and a PVC still within its grace period must not fire."""
    cluster = load_cluster_snapshot("pvc_unbound_clean")
    findings = check.run(Snapshot(cluster=cluster))

    assert findings == []


def _claim(storage_class: str | None) -> dict[str, object]:
    return {
        "name": "data",
        "namespace": "shop",
        "phase": "Pending",
        "storage_class": storage_class,
        "creation_timestamp": NOW - timedelta(days=3650),
    }


def test_missing_class_and_no_default_class_detected() -> None:
    for storage_class, expected in ((None, "no default"), ("gone", "does not exist")):
        [finding] = check.run(snapshot_of(pvcs=[_claim(storage_class)]))
        assert expected in finding.probable_cause


def test_static_claim_not_flagged() -> None:
    assert check.run(snapshot_of(pvcs=[_claim("")])) == []


def test_stuck_ebs_claim_detected_when_the_driver_runs() -> None:
    ebs = {"name": "gp3", "provisioner": "ebs.csi.aws.com"}
    driver = {"kind": "Deployment", "name": "ebs-csi-controller", "namespace": "kube-system"}
    snapshot = snapshot_of(pvcs=[_claim("gp3")], storage_classes=[ebs], workloads=[driver])

    assert len(check.run(snapshot)) == 1
