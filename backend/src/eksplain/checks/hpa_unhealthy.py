"""hpa.unhealthy: a HorizontalPodAutoscaler that cannot scale, or has no room left.

From the autoscaler's own conditions:
  - `AbleToScale` False: it cannot read or change its target (medium);
  - `ScalingActive` False: it has no usable metrics (medium). Not reported for an
    autoscaler younger than 5 minutes, or when scaling is off because the target has 0
    replicas;
  - `ScalingLimited` True with `TooManyReplicas` at `maxReplicas`: it wants more pods than
    it may run (low).
"""

from __future__ import annotations

from datetime import timedelta

from eksplain.checks.base import Snapshot
from eksplain.checks.common import finding
from eksplain.collectors.k8s_snapshot import ConditionInfo, HpaInfo
from eksplain.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "hpa.unhealthy"
_METRICS_GRACE = timedelta(minutes=5)


class HpaUnhealthyCheck:
    id = CHECK_ID
    title = "Autoscaler cannot do its job"
    category = Category.WORKLOAD
    needs = "hpas"

    def run(self, snapshot: Snapshot) -> list[Finding]:
        findings: list[Finding] = []
        for hpa in snapshot.cluster.hpas or []:
            problem = self._problem(snapshot, hpa)
            if problem is None:
                continue
            condition, severity, cause = problem
            evidence: dict[str, object] = {
                "target": f"{hpa.target_kind}/{hpa.target_name}",
                "condition": condition.type,
                "reason": condition.reason,
                "message": condition.message,
                "current_replicas": hpa.current_replicas,
                "max_replicas": hpa.max_replicas,
            }
            findings.append(
                finding(
                    CHECK_ID,
                    self.title,
                    self.category,
                    severity,
                    ResourceRef(
                        kind="HorizontalPodAutoscaler", namespace=hpa.namespace, name=hpa.name
                    ),
                    evidence,
                    cause,
                    "`kubectl describe hpa <name>` shows why. Check that the target exists, "
                    "that metrics-server runs and the pods set CPU and memory requests, or "
                    "raise `maxReplicas`.",
                )
            )
        return findings

    def _problem(
        self, snapshot: Snapshot, hpa: HpaInfo
    ) -> tuple[ConditionInfo, Severity, str] | None:
        conditions = {c.type: c for c in hpa.conditions}
        able = conditions.get("AbleToScale")
        if able and able.status == "False":
            cause = f"The autoscaler '{hpa.name}' cannot scale {hpa.target_name}."
            return able, Severity.MEDIUM, cause
        active = conditions.get("ScalingActive")
        created = hpa.creation_timestamp
        if (
            active
            and active.status == "False"
            and active.reason != "ScalingDisabled"
            and (created is None or snapshot.cluster.collected_at - created >= _METRICS_GRACE)
        ):
            cause = (
                f"The autoscaler '{hpa.name}' gets no usable metrics, so it does not scale "
                f"{hpa.target_name}."
            )
            return active, Severity.MEDIUM, cause
        limited = conditions.get("ScalingLimited")
        if (
            limited
            and limited.status == "True"
            and limited.reason == "TooManyReplicas"
            and (hpa.current_replicas or 0) >= hpa.max_replicas
        ):
            cause = (
                f"{hpa.target_name} runs the most pods its autoscaler allows "
                f"({hpa.max_replicas}) and needs more."
            )
            return limited, Severity.LOW, cause
        return None


check = HpaUnhealthyCheck()
