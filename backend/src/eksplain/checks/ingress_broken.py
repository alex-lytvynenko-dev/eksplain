"""ingress.broken: an Ingress that cannot route what it says it routes.

Reported, one finding per Ingress:
  - a backend names a Service that does not exist, or a port the Service does not have;
  - it names an IngressClass that does not exist;
  - it belongs to an AWS load balancer class and still has no address after 5 minutes.
    Other controllers need not set an address, so their Ingresses are not judged by it.
A Service without pods is `svc.noendpoints`'s finding, not repeated here.
"""

from __future__ import annotations

from datetime import timedelta

from eksplain.checks.base import Snapshot
from eksplain.checks.common import finding
from eksplain.collectors.k8s_snapshot import IngressInfo
from eksplain.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "ingress.broken"
_ALB_CONTROLLERS = ("ingress.k8s.aws/alb", "eks.amazonaws.com/alb")
_ADDRESS_GRACE = timedelta(minutes=5)
# The AWS Load Balancer Controller's "port" for an action defined in an annotation: the
# backend names the action, not a Service.
_ANNOTATION_PORT = "use-annotation"


class IngressBrokenCheck:
    id = CHECK_ID
    title = "Ingress cannot route traffic"
    category = Category.NETWORKING
    needs = "ingresses"

    def run(self, snapshot: Snapshot) -> list[Finding]:
        cluster = snapshot.cluster
        services = {(s.namespace, s.name): s for s in cluster.services}
        findings: list[Finding] = []
        for ingress in cluster.ingresses or []:
            missing: list[str] = []
            wrong_ports: list[str] = []
            for backend in ingress.backends:
                if backend.port == _ANNOTATION_PORT:
                    continue
                service = services.get((ingress.namespace, backend.service))
                if service is None:
                    missing.append(backend.service)
                elif backend.port and service.ports and backend.port not in service.ports:
                    wrong_ports.append(f"{backend.service}:{backend.port}")
            missing_class = self._missing_class(snapshot, ingress)
            no_address = self._no_address(snapshot, ingress)
            if not (missing or wrong_ports or missing_class or no_address):
                continue

            causes = []
            if missing:
                causes.append(f"it sends traffic to Service(s) {_names(missing)} that do not exist")
            if wrong_ports:
                causes.append(f"it uses Service port(s) {_names(wrong_ports)} that do not exist")
            if missing_class:
                causes.append(f"its IngressClass '{missing_class}' does not exist")
            if no_address:
                causes.append("no load balancer has been created for it")
            evidence: dict[str, object] = {
                "missing_services": sorted(set(missing)),
                "wrong_ports": sorted(set(wrong_ports)),
                "missing_ingress_class": missing_class,
                "no_address": no_address,
            }
            findings.append(
                finding(
                    CHECK_ID,
                    self.title,
                    self.category,
                    Severity.HIGH if missing or wrong_ports else Severity.MEDIUM,
                    ResourceRef(kind="Ingress", namespace=ingress.namespace, name=ingress.name),
                    evidence,
                    f"Ingress '{ingress.name}' is broken: {'; '.join(causes)}.",
                    "`kubectl describe ingress <name>` shows its backends and the "
                    "controller's events. Correct the Service name or port, or the "
                    "IngressClass. For a missing load balancer, read the log of the AWS "
                    "Load Balancer Controller.",
                )
            )
        return findings

    def _missing_class(self, snapshot: Snapshot, ingress: IngressInfo) -> str | None:
        classes = snapshot.cluster.ingress_classes
        # k3s and others accept a class named only by the old annotation, without an object.
        if classes is None or not classes or ingress.ingress_class is None:
            return None
        known = {c.name for c in classes}
        return None if ingress.ingress_class in known else ingress.ingress_class

    def _no_address(self, snapshot: Snapshot, ingress: IngressInfo) -> bool:
        created = ingress.creation_timestamp
        if ingress.address_count or created is None:
            return False
        if snapshot.cluster.collected_at - created < _ADDRESS_GRACE:
            return False
        return any(
            c.controller in _ALB_CONTROLLERS
            and (
                c.name == ingress.ingress_class or (ingress.ingress_class is None and c.is_default)
            )
            for c in snapshot.cluster.ingress_classes or []
        )


def _names(values: list[str]) -> str:
    return ", ".join(f"'{v}'" for v in sorted(set(values)))


check = IngressBrokenCheck()
