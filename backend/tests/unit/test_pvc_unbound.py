from __future__ import annotations

from helpers import load_cluster_snapshot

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
