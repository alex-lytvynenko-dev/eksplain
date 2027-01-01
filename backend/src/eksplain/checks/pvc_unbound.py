"""pvc.unbound — detects PVCs stuck Pending.

Detection: a PVC that has been Pending for `settings.pvc_grace_period_s` (default 120s,
`EKSPLAIN_PVC_GRACE_PERIOD_S`), when
  - its StorageClass does not exist, or it names none and there is no default class, or
  - its binding mode is `Immediate`, or
  - its binding mode is `WaitForFirstConsumer` and a Pending Pod uses it (without one,
    Pending is normal).
Skipped: `storageClassName: ""` (bound by hand), and EBS claims while no EBS CSI driver
runs, which `eks.ebs_csi` reports.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from eksplain.checks.base import Snapshot
from eksplain.checks.eks_ebs_csi import EBS_PROVISIONERS, ebs_csi_controller_present
from eksplain.collectors.k8s_snapshot import StorageClassInfo
from eksplain.config import settings
from eksplain.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "pvc.unbound"
DOCS_LINK = "docs/checks.md#pvcunbound"


def _cause(name: str | None, storage_class: StorageClassInfo | None) -> str:
    if name is None:
        return (
            "The PVC names no StorageClass and the cluster has no default one, so nothing "
            "will create a volume for it."
        )
    if storage_class is None:
        return f"The PVC asks for StorageClass '{name}', which does not exist in the cluster."
    return (
        "The PVC has been Pending past the grace period with no PersistentVolume bound to "
        f"it. The provisioner of StorageClass '{name}' ('{storage_class.provisioner}') has "
        "not created one."
    )


class PvcUnboundCheck:
    id = CHECK_ID
    title = "PersistentVolumeClaim stuck Pending"
    category = Category.STORAGE

    def run(self, snapshot: Snapshot) -> list[Finding]:
        findings: list[Finding] = []
        now = datetime.now(UTC)
        grace_period = timedelta(seconds=settings.pvc_grace_period_s)
        storage_classes_by_name = {sc.name: sc for sc in snapshot.cluster.storage_classes}
        ebs_driver = ebs_csi_controller_present(snapshot.cluster)

        for pvc in snapshot.cluster.pvcs:
            if pvc.phase != "Pending":
                continue
            if pvc.storage_class == "":
                continue  # binds only to a volume that someone creates by hand
            name = pvc.storage_class
            storage_class = storage_classes_by_name.get(name) if name else None
            if name is None and any(sc.is_default for sc in snapshot.cluster.storage_classes):
                continue  # Kubernetes is about to fill in the default class
            if storage_class and storage_class.provisioner in EBS_PROVISIONERS and not ebs_driver:
                continue  # eks.ebs_csi reports this one, with the reason
            if pvc.creation_timestamp is None:
                continue
            age = now - pvc.creation_timestamp
            if age < grace_period:
                continue

            binding_mode = (storage_class and storage_class.volume_binding_mode) or "Immediate"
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
                "provisioner": storage_class.provisioner if storage_class else None,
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
                    probable_cause=_cause(name, storage_class),
                    remediation=(
                        "Confirm that the StorageClass exists and that its provisioner is "
                        "installed and healthy, and that capacity and quota are available. "
                        "`kubectl describe pvc <pvc>` shows provisioning events."
                    ),
                    docs_link=DOCS_LINK,
                    timestamp=datetime.now(UTC),
                )
            )
        return findings


check = PvcUnboundCheck()
