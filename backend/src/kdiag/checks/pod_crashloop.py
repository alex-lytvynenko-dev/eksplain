"""pod.crashloop — detects containers stuck in CrashLoopBackOff.

Detection: container status `waiting.reason == "CrashLoopBackOff"`.
Evidence: restart count, last terminated exit code + reason (if available), and a log
excerpt from the previous terminated container (fetched by the collector; may be None
if unavailable — RBAC-denied/absent previous container soft-degrades per DECISIONS D9).
"""

from __future__ import annotations

from datetime import UTC, datetime

from kdiag.checks.base import Snapshot
from kdiag.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "pod.crashloop"
DOCS_LINK = "docs/checks.md#podcrashloop"


class PodCrashloopCheck:
    id = CHECK_ID
    title = "Pod in CrashLoopBackOff"
    category = Category.WORKLOAD

    def run(self, snapshot: Snapshot) -> list[Finding]:
        findings: list[Finding] = []
        for pod in snapshot.cluster.pods:
            for container in pod.containers:
                if container.state.waiting_reason != "CrashLoopBackOff":
                    continue
                resource = ResourceRef(
                    kind="Pod", namespace=pod.namespace, name=pod.name, uid=pod.uid
                )
                evidence: dict[str, object] = {
                    "container": container.name,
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
