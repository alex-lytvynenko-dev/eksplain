"""svc.noendpoints — detects a Service whose selector matches no ready Pod.

Detection: a Service with a non-empty `spec.selector` (excludes headless/
externalName/selector-less Services, which legitimately have no Endpoints object
tied to pod selection) whose Endpoints object has zero ready addresses (or no
Endpoints object at all, e.g. just created / never populated).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from eksplain.checks.base import Snapshot
from eksplain.collectors.k8s_snapshot import ServiceInfo
from eksplain.config import settings
from eksplain.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "svc.noendpoints"
DOCS_LINK = "docs/checks.md#svcnoendpoints"


def _scaled_to_zero(snapshot: Snapshot, svc: ServiceInfo) -> bool:
    """True if every workload behind the Service is scaled to 0, which someone chose."""
    behind = [
        w
        for w in snapshot.cluster.workloads
        if w.namespace == svc.namespace and svc.selector.items() <= w.pod_labels.items()
    ]
    return bool(behind) and all(w.desired_replicas == 0 for w in behind)


class SvcNoEndpointsCheck:
    id = CHECK_ID
    title = "Service has no ready endpoints"
    category = Category.NETWORKING

    def run(self, snapshot: Snapshot) -> list[Finding]:
        findings: list[Finding] = []
        endpoints_by_key = {(ep.namespace, ep.name): ep for ep in snapshot.cluster.endpoints}
        for svc in snapshot.cluster.services:
            if not svc.selector:
                continue
            endpoints = endpoints_by_key.get((svc.namespace, svc.name))
            address_count = endpoints.address_count if endpoints is not None else 0
            if address_count > 0:
                continue
            created = svc.creation_timestamp
            if created and snapshot.cluster.collected_at - created < timedelta(
                seconds=settings.svc_grace_period_s
            ):
                continue
            if _scaled_to_zero(snapshot, svc):
                continue

            resource = ResourceRef(kind="Service", namespace=svc.namespace, name=svc.name)
            evidence: dict[str, object] = {
                "selector": svc.selector,
                "address_count": address_count,
                "endpoints_object_present": endpoints is not None,
            }
            findings.append(
                Finding(
                    id=Finding.make_id(CHECK_ID, resource),
                    check_id=CHECK_ID,
                    title=self.title,
                    severity=Severity.HIGH,
                    category=self.category,
                    resource=resource,
                    evidence=evidence,
                    probable_cause=(
                        f"No running, ready Pod matches Service '{svc.name}'s selector "
                        f"{svc.selector}, so it has no endpoints to route traffic to."
                    ),
                    remediation=(
                        "Check that a Deployment/Pod with matching labels exists and is Ready "
                        "(`kubectl get pods -l <selector> -n <namespace>`), and that the "
                        "Service's selector matches the pod template's labels exactly."
                    ),
                    docs_link=DOCS_LINK,
                    timestamp=datetime.now(UTC),
                )
            )
        return findings


check = SvcNoEndpointsCheck()
