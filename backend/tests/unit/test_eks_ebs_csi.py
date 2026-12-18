from __future__ import annotations

from helpers import load_cluster_snapshot

from kdiag.checks.base import Snapshot
from kdiag.checks.eks_ebs_csi import check
from kdiag.models import Severity


def test_pvc_on_ebs_csi_storage_class_with_no_controller_detected() -> None:
    cluster = load_cluster_snapshot("eks_ebs_csi_positive")
    findings = check.run(Snapshot(cluster=cluster))

    assert len(findings) == 1
    finding = findings[0]
    assert finding.resource.kind == "PersistentVolumeClaim"
    assert finding.resource.namespace == "kdiag-scenario-eks-ebs-csi"
    assert finding.resource.name == "ebs-pvc-demo"
    assert finding.severity == Severity.HIGH


def test_controller_present_not_flagged() -> None:
    """DECISIONS D14: this negative case is unit-fixture-only."""
    cluster = load_cluster_snapshot("eks_ebs_csi_clean")
    findings = check.run(Snapshot(cluster=cluster))

    assert findings == []
