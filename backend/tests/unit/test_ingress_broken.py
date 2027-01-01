from __future__ import annotations

from datetime import timedelta

from helpers import NOW, snapshot_of

from eksplain.checks.ingress_broken import check
from eksplain.models import Severity

_SERVICE = {"name": "web", "namespace": "shop", "type": "ClusterIP", "ports": ["80", "http"]}
_ALB = {"name": "alb", "controller": "ingress.k8s.aws/alb"}


def _ingress(*backends: tuple[str, str], **extra: object) -> dict[str, object]:
    return {
        "name": "shop",
        "namespace": "shop",
        "backends": [{"service": s, "port": p} for s, p in backends],
        "creation_timestamp": NOW - timedelta(hours=1),
    } | extra


def test_missing_service_and_wrong_port_detected() -> None:
    snapshot = snapshot_of(
        services=[_SERVICE], ingresses=[_ingress(("web", "8080"), ("cart", "80"))]
    )
    [finding] = check.run(snapshot)

    assert finding.severity == Severity.HIGH
    assert finding.evidence["missing_services"] == ["cart"]
    assert finding.evidence["wrong_ports"] == ["web:8080"]


def test_named_port_and_alb_action_not_flagged() -> None:
    ingress = _ingress(("web", "http"), ("redirect", "use-annotation"))

    assert check.run(snapshot_of(services=[_SERVICE], ingresses=[ingress])) == []


def test_unknown_class_detected() -> None:
    ingress = _ingress(("web", "80"), ingress_class="nginx", address_count=1)
    snapshot = snapshot_of(services=[_SERVICE], ingresses=[ingress], ingress_classes=[_ALB])

    [finding] = check.run(snapshot)
    assert finding.evidence["missing_ingress_class"] == "nginx"


def test_only_an_alb_ingress_must_have_an_address() -> None:
    nginx = {"name": "nginx", "controller": "k8s.io/ingress-nginx"}
    for name, controller, expected in (("alb", _ALB, 1), ("nginx", nginx, 0)):
        snapshot = snapshot_of(
            services=[_SERVICE],
            ingresses=[_ingress(("web", "80"), ingress_class=name)],
            ingress_classes=[controller],
        )
        assert len(check.run(snapshot)) == expected


def test_not_collected_gives_no_findings() -> None:
    assert check.run(snapshot_of()) == []
