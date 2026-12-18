from __future__ import annotations

from helpers import load_cluster_snapshot

from kdiag.checks.base import Snapshot
from kdiag.checks.eks_lb_controller import check
from kdiag.models import Severity


def test_loadbalancer_service_with_no_ingress_past_grace_period_detected() -> None:
    cluster = load_cluster_snapshot("eks_lb_controller_positive")
    findings = check.run(Snapshot(cluster=cluster))

    assert len(findings) == 1
    finding = findings[0]
    assert finding.resource.kind == "Service"
    assert finding.resource.namespace == "kdiag-scenario-eks-lb-controller"
    assert finding.resource.name == "lb-demo"
    assert finding.severity == Severity.MEDIUM
    assert finding.evidence["controller_present"] is False


def test_loadbalancer_with_ingress_and_clusterip_service_not_flagged() -> None:
    """DECISIONS D14: the controller-present/working negative case is unit-fixture-only."""
    cluster = load_cluster_snapshot("eks_lb_controller_clean")
    findings = check.run(Snapshot(cluster=cluster))

    assert findings == []
