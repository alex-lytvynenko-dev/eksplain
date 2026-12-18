"""workload.noresources — detects workloads with containers missing both resource
requests AND limits entirely.

Detection: for each Deployment/DaemonSet/StatefulSet, any container in its pod
template spec with an empty `resources.requests` AND an empty `resources.limits`
(collected once per workload by `k8s_collector.py`, not derived per pod, so this
rolls up to a single Finding per workload even if it has many replicas).
"""

from __future__ import annotations

from datetime import UTC, datetime

from eksplain.checks.base import Snapshot
from eksplain.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "workload.noresources"
DOCS_LINK = "docs/checks.md#workloadnoresources"


class WorkloadNoResourcesCheck:
    id = CHECK_ID
    title = "Workload container has no resource requests or limits"
    category = Category.WORKLOAD

    def run(self, snapshot: Snapshot) -> list[Finding]:
        findings: list[Finding] = []
        for workload in snapshot.cluster.workloads:
            missing = [
                c.name for c in workload.containers if not c.has_requests and not c.has_limits
            ]
            if not missing:
                continue

            resource = ResourceRef(
                kind=workload.kind, namespace=workload.namespace, name=workload.name
            )
            evidence: dict[str, object] = {
                "containers_missing_resources": missing,
                "container_count": len(workload.containers),
            }
            findings.append(
                Finding(
                    id=Finding.make_id(CHECK_ID, resource),
                    check_id=CHECK_ID,
                    title=self.title,
                    severity=Severity.LOW,
                    category=self.category,
                    resource=resource,
                    evidence=evidence,
                    probable_cause=(
                        f"{workload.kind} '{workload.name}' has container(s) "
                        f"({', '.join(missing)}) with no CPU/memory requests or limits set, "
                        "making scheduling and QoS behaviour unpredictable."
                    ),
                    remediation=(
                        "Add `resources.requests`/`resources.limits` for CPU and memory to the "
                        "pod template spec, sized from observed usage "
                        "(`kubectl top pod --containers`)."
                    ),
                    docs_link=DOCS_LINK,
                    timestamp=datetime.now(UTC),
                )
            )
        return findings


check = WorkloadNoResourcesCheck()
