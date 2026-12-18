"""pvc.unbound — detects PVCs stuck Pending (DECISIONS D15).

Detection (D15):
  - Skip any PVC with no `storageClassName` resolvable in the snapshot (can't
    determine binding mode reliably; soft-degrade, not a false negative we can fix
    without guessing at the cluster's default StorageClass annotation, which isn't
    currently collected).
  - Skip any PVC whose StorageClass provisioner is `ebs.csi.aws.com` — that's
    `eks.ebs_csi`'s job (Phase 3b), never duplicate the finding here.
  - Otherwise, a PVC is a candidate only once it has been `Pending` for at least
    `settings.pvc_grace_period_s` (default 120s, `KDIAG_PVC_GRACE_PERIOD_S`).
  - For `Immediate`-mode (or unspecified/other) binding, being Pending past the
    grace period is sufficient on its own (nothing will ever bind it without a
    provisioner).
  - For `WaitForFirstConsumer`-mode, Pending-before-a-consumer-exists is normal, so
    this additionally requires a Pending/unscheduled consumer Pod (same namespace,
    referencing the PVC by name in its volumes) before firing.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from kdiag.checks.base import Snapshot
from kdiag.config import settings
from kdiag.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "pvc.unbound"
DOCS_LINK = "docs/checks.md#pvcunbound"
_EBS_CSI_PROVISIONER = "ebs.csi.aws.com"


class PvcUnboundCheck:
    id = CHECK_ID
    title = "PersistentVolumeClaim stuck Pending"
    category = Category.STORAGE

    def run(self, snapshot: Snapshot) -> list[Finding]:
        findings: list[Finding] = []
        now = datetime.now(UTC)
        grace_period = timedelta(seconds=settings.pvc_grace_period_s)
        storage_classes_by_name = {sc.name: sc for sc in snapshot.cluster.storage_classes}

        for pvc in snapshot.cluster.pvcs:
            if pvc.phase != "Pending":
                continue
            if pvc.storage_class is None:
                continue
            storage_class = storage_classes_by_name.get(pvc.storage_class)
            if storage_class is None:
                continue
            if storage_class.provisioner == _EBS_CSI_PROVISIONER:
                continue  # eks.ebs_csi's job (Phase 3b), avoid a duplicate finding
            if pvc.creation_timestamp is None:
                continue
            age = now - pvc.creation_timestamp
            if age < grace_period:
                continue

            binding_mode = storage_class.volume_binding_mode or "Immediate"
            pending_consumer: str | None = None
            if binding_mode == "WaitForFirstConsumer":
                consumer = next(
                    (
                        pod
                        for pod in snapshot.cluster.pods
                        if pod.namespace == pvc.namespace
                        and pvc.name in pod.pvc_claim_names
                        and pod.phase == "Pending"
                    ),
                    None,
                )
                if consumer is None:
                    continue
                pending_consumer = consumer.name

            resource = ResourceRef(
                kind="PersistentVolumeClaim", namespace=pvc.namespace, name=pvc.name
            )
            evidence: dict[str, object] = {
                "storage_class": pvc.storage_class,
                "volume_binding_mode": binding_mode,
                "provisioner": storage_class.provisioner,
                "age_seconds": int(age.total_seconds()),
                "grace_period_seconds": settings.pvc_grace_period_s,
                "pending_consumer_pod": pending_consumer,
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
                        "The PVC has been Pending past the grace period with no PersistentVolume "
                        "bound to it — most likely no provisioner is satisfying this "
                        f"StorageClass ('{pvc.storage_class}', provisioner "
                        f"'{storage_class.provisioner}')."
                    ),
                    remediation=(
                        "Confirm the StorageClass's provisioner is installed and healthy, and "
                        "that underlying capacity/quota is available. "
                        "`kubectl describe pvc <pvc>` shows provisioning events."
                    ),
                    docs_link=DOCS_LINK,
                    timestamp=datetime.now(UTC),
                )
            )
        return findings


check = PvcUnboundCheck()
