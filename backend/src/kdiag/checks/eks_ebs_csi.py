"""eks.ebs_csi — detects a PersistentVolumeClaim using the EBS CSI driver's
provisioner (`ebs.csi.aws.com`, i.e. a gp2/gp3-style StorageClass) while no
ebs-csi-controller-ish Deployment/Pod exists anywhere in the cluster to actually
service it.

Controller-presence heuristic (DECISIONS D22): matched by a case-insensitive `"ebs-
csi"` substring in either a workload's name (`ClusterSnapshot.workloads`, covers a
Deployment such as the real `ebs-csi-controller`) or a pod's name
(`ClusterSnapshot.pods`, covers a controller run as bare pods or whose owning
Deployment wasn't collected for some reason) — a name-substring match rather than an
exact `ebs-csi-controller` equality so the driver's real Helm-chart release naming
variations (e.g. `aws-ebs-csi-driver-controller`) aren't missed by an over-strict
match.

Per DECISIONS D14, this check's negative/"controller present" case is unit-tested
only, not exercised live — the live VM genuinely has no EBS CSI driver deployed
anywhere (permanent mock-environment fixture state), so there is nothing to stand up
as a live "present and healthy" fixture without faking a controller that would
provision nothing anyway.

Overlap with `pvc.unbound` (DECISIONS D15): `pvc.unbound` already skips any PVC
whose StorageClass provisioner is `ebs.csi.aws.com`, specifically so this check owns
that case exclusively — no duplicate finding on the same PVC.
"""

from __future__ import annotations

from datetime import UTC, datetime

from kdiag.checks.base import Snapshot
from kdiag.collectors.k8s_snapshot import ClusterSnapshot
from kdiag.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "eks.ebs_csi"
DOCS_LINK = "docs/checks.md#eksebscsi"
_EBS_CSI_PROVISIONER = "ebs.csi.aws.com"
_EBS_CSI_NAME_SUBSTRING = "ebs-csi"


def _ebs_csi_controller_present(cluster: ClusterSnapshot) -> bool:
    if any(_EBS_CSI_NAME_SUBSTRING in w.name.lower() for w in cluster.workloads):
        return True
    return any(_EBS_CSI_NAME_SUBSTRING in p.name.lower() for p in cluster.pods)


class EksEbsCsiCheck:
    id = CHECK_ID
    title = "EBS CSI driver missing for in-use StorageClass"
    category = Category.EKS_ADDONS

    def run(self, snapshot: Snapshot) -> list[Finding]:
        if _ebs_csi_controller_present(snapshot.cluster):
            return []

        storage_classes_by_name = {sc.name: sc for sc in snapshot.cluster.storage_classes}
        findings: list[Finding] = []
        for pvc in snapshot.cluster.pvcs:
            if pvc.phase == "Bound" or pvc.storage_class is None:
                continue
            storage_class = storage_classes_by_name.get(pvc.storage_class)
            if storage_class is None or storage_class.provisioner != _EBS_CSI_PROVISIONER:
                continue

            resource = ResourceRef(
                kind="PersistentVolumeClaim", namespace=pvc.namespace, name=pvc.name
            )
            evidence: dict[str, object] = {
                "storage_class": pvc.storage_class,
                "provisioner": storage_class.provisioner,
                "phase": pvc.phase,
                "ebs_csi_controller_present": False,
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
                        f"PersistentVolumeClaim '{pvc.namespace}/{pvc.name}' requests "
                        f"StorageClass '{pvc.storage_class}' (provisioner "
                        f"'{storage_class.provisioner}'), but no EBS CSI controller Deployment "
                        "or Pod is present in the cluster to provision it."
                    ),
                    remediation=(
                        "Install the AWS EBS CSI driver add-on (`eksctl create addon "
                        "--name aws-ebs-csi-driver` or the Helm chart) and ensure its "
                        "controller Deployment is Running."
                    ),
                    docs_link=DOCS_LINK,
                    timestamp=datetime.now(UTC),
                )
            )
        return findings


check = EksEbsCsiCheck()
