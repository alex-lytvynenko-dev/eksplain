"""pod.oomkilled — detects containers whose last termination reason was OOMKilled.

Detection: container `lastState.terminated.reason == "OOMKilled"`.
Evidence: exit code, container name, restart count.
"""

from __future__ import annotations

from datetime import UTC, datetime

from eksplain.checks.base import Snapshot
from eksplain.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "pod.oomkilled"
DOCS_LINK = "docs/checks.md#podoomkilled"


class PodOomKilledCheck:
    id = CHECK_ID
    title = "Container OOMKilled"
    category = Category.WORKLOAD

    def run(self, snapshot: Snapshot) -> list[Finding]:
        findings: list[Finding] = []
        for pod in snapshot.cluster.pods:
            failing = [
                c
                for c in pod.containers
                if "OOMKilled" in (c.state.terminated_reason, c.last_state.terminated_reason)
            ]
            # One finding per pod, which names every container that has the fault.
            if failing:
                container = failing[0]
                resource = ResourceRef(
                    kind="Pod", namespace=pod.namespace, name=pod.name, uid=pod.uid
                )
                evidence: dict[str, object] = {
                    "container": container.name,
                    "containers": [c.name for c in failing],
                    "exit_code": container.last_state.terminated_exit_code
                    if container.last_state.terminated_reason == "OOMKilled"
                    else container.state.terminated_exit_code,
                    "restart_count": container.restart_count,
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
                            f"Container '{container.name}' exceeded its memory limit and was "
                            "killed by the kernel OOM killer."
                        ),
                        remediation=(
                            "Raise the container's memory limit if the workload's actual usage is "
                            "legitimate, or investigate a possible memory leak. Check "
                            "`kubectl describe pod <pod>` for the configured limit vs. observed "
                            "usage (`kubectl top pod <pod> --containers`)."
                        ),
                        docs_link=DOCS_LINK,
                        timestamp=datetime.now(UTC),
                    )
                )
        return findings


check = PodOomKilledCheck()
