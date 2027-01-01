"""deployment.rollout: a Deployment whose new version does not roll out.

Two conditions that the Deployment controller sets:
  - `Progressing` False with `ProgressDeadlineExceeded`: the new pods did not become
    ready in time;
  - `ReplicaFailure` True: pods cannot even be created (quota, admission webhook, ...).

When the pods themselves show why (crash loop, image pull, no node), the pod checks
report that, and the stalled rollout is not reported a second time.
"""

from __future__ import annotations

from datetime import datetime

from eksplain.checks.base import Snapshot
from eksplain.checks.common import finding
from eksplain.collectors.k8s_snapshot import PodInfo, WorkloadInfo, is_crash_looping
from eksplain.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "deployment.rollout"
_POD_FAULTS = {"ImagePullBackOff", "ErrImagePull", "InvalidImageName"}


def _explained_by_pods(workload: WorkloadInfo, pods: list[PodInfo], now: datetime) -> bool:
    return any(
        pod.namespace == workload.namespace
        and pod.owner_kind == "ReplicaSet"
        and (pod.owner_name or "").startswith(f"{workload.name}-")
        and (
            (pod.phase == "Pending" and pod.node_name is None)
            or any(
                c.state.waiting_reason in _POD_FAULTS or is_crash_looping(c, pod.phase, now)
                for c in pod.containers
            )
        )
        for pod in pods
    )


class DeploymentRolloutCheck:
    id = CHECK_ID
    title = "Deployment rollout is stuck"
    category = Category.WORKLOAD

    def run(self, snapshot: Snapshot) -> list[Finding]:
        findings: list[Finding] = []
        for workload in snapshot.cluster.workloads:
            if workload.kind != "Deployment" or workload.desired_replicas == 0:
                continue
            conditions = {c.type: c for c in workload.conditions}
            failure = conditions.get("ReplicaFailure")
            progressing = conditions.get("Progressing")
            if failure and failure.status == "True":
                condition, what = failure, "cannot create its pods"
            elif (
                progressing
                and progressing.status == "False"
                and progressing.reason == "ProgressDeadlineExceeded"
                and not _explained_by_pods(
                    workload, snapshot.cluster.pods, snapshot.cluster.collected_at
                )
            ):
                condition, what = progressing, "has new pods that did not become ready in time"
            else:
                continue
            evidence: dict[str, object] = {
                "reason": condition.reason,
                "message": condition.message,
                "desired_replicas": workload.desired_replicas,
                "available_replicas": workload.available_replicas or 0,
            }
            findings.append(
                finding(
                    CHECK_ID,
                    self.title,
                    self.category,
                    Severity.HIGH,
                    ResourceRef(
                        kind="Deployment", namespace=workload.namespace, name=workload.name
                    ),
                    evidence,
                    f"Deployment '{workload.name}' {what}.",
                    "`kubectl rollout status` and `kubectl describe deployment` show where it "
                    "stops. Fix the cause, or go back with `kubectl rollout undo`.",
                )
            )
        return findings


check = DeploymentRolloutCheck()
