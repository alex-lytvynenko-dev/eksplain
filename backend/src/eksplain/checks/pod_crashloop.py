"""pod.crashloop — detects containers stuck in CrashLoopBackOff.

Detection: container status `waiting.reason == "CrashLoopBackOff"`, or a container that
restarted at least twice and is between two restarts (see `is_crash_looping`).
Evidence: restart count, last terminated exit code + reason (if available), and a log
excerpt from the previous terminated container (fetched by the collector; may be None
if unavailable — RBAC-denied/absent previous container soft-degrades).
"""

from __future__ import annotations

from datetime import UTC, datetime

from eksplain.checks.base import Snapshot
from eksplain.collectors.k8s_snapshot import is_crash_looping
from eksplain.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "pod.crashloop"
DOCS_LINK = "docs/checks.md#podcrashloop"


class PodCrashloopCheck:
    id = CHECK_ID
    title = "Pod in CrashLoopBackOff"
    category = Category.WORKLOAD

    def run(self, snapshot: Snapshot) -> list[Finding]:
        findings: list[Finding] = []
        for pod in snapshot.cluster.pods:
            now = snapshot.cluster.collected_at
            failing = [c for c in pod.containers if is_crash_looping(c, pod.phase, now)]
            # One finding per pod, which names every container that has the fault.
            if failing:
                container = failing[0]
                resource = ResourceRef(
                    kind="Pod", namespace=pod.namespace, name=pod.name, uid=pod.uid
                )
                evidence: dict[str, object] = {
                    "container": container.name,
                    "containers": [c.name for c in failing],
                    "restart_count": container.restart_count,
                    "last_exit_code": container.last_state.terminated_exit_code,
                    "last_terminated_reason": container.last_state.terminated_reason,
                    "log_excerpt": container.log_excerpt,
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
                            f"Container '{container.name}' is repeatedly crashing and being "
                            "restarted by the kubelet (CrashLoopBackOff)."
                        ),
                        remediation=(
                            "Inspect the log excerpt and the last exit code/reason above. Common "
                            "causes: an application startup error, missing config/secret, a "
                            "failing dependency, or a bad image/entrypoint. Use "
                            "`kubectl logs <pod> -c <container> --previous` for the full log and "
                            "`kubectl describe pod <pod>` for recent events."
                        ),
                        docs_link=DOCS_LINK,
                        timestamp=datetime.now(UTC),
                    )
                )
        return findings


check = PodCrashloopCheck()
