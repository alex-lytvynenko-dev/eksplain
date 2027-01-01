"""pod.imagepull — detects containers stuck pulling a bad/unavailable image.

Detection: container status `waiting.reason` in {"ImagePullBackOff", "ErrImagePull"}.
Evidence: image name, container name, and the kubelet's waiting message (which
usually names the registry error — not found, unauthorized, manifest unknown, etc).
"""

from __future__ import annotations

from datetime import UTC, datetime

from eksplain.checks.base import Snapshot
from eksplain.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "pod.imagepull"
DOCS_LINK = "docs/checks.md#podimagepull"
_BAD_REASONS = {"ImagePullBackOff", "ErrImagePull", "InvalidImageName"}


class PodImagePullCheck:
    id = CHECK_ID
    title = "Pod image pull failing"
    category = Category.WORKLOAD

    def run(self, snapshot: Snapshot) -> list[Finding]:
        findings: list[Finding] = []
        for pod in snapshot.cluster.pods:
            failing = [c for c in pod.containers if c.state.waiting_reason in _BAD_REASONS]
            # One finding per pod, which names every container that has the fault.
            if failing:
                container = failing[0]
                resource = ResourceRef(
                    kind="Pod", namespace=pod.namespace, name=pod.name, uid=pod.uid
                )
                evidence: dict[str, object] = {
                    "container": container.name,
                    "containers": [c.name for c in failing],
                    "image": container.image,
                    "waiting_reason": container.state.waiting_reason,
                    "waiting_message": container.state.waiting_message,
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
                            f"Container '{container.name}' cannot pull image "
                            f"'{container.image}' ({container.state.waiting_reason})."
                        ),
                        remediation=(
                            "Check the image name/tag for typos, confirm the image exists in "
                            "the registry, and verify any imagePullSecrets/registry credentials "
                            "are correct and not expired. `kubectl describe pod <pod>` shows the "
                            "full pull error."
                        ),
                        docs_link=DOCS_LINK,
                        timestamp=datetime.now(UTC),
                    )
                )
        return findings


check = PodImagePullCheck()
