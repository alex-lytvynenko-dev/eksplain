"""eks.lb_controller — detects a `type: LoadBalancer` Service with no
`status.loadBalancer.ingress` after a grace period, correlated with the
aws-load-balancer-controller's presence/absence in the cluster.

Detection: a Service with `spec.type == "LoadBalancer"` and
`status.loadBalancer.ingress` empty (`ServiceInfo.load_balancer_ingress_count == 0`)
for at least `settings.lb_grace_period_s` (default 60s, `KDIAG_LB_GRACE_PERIOD_S` —
short relative to `pvc.unbound`'s 120s default, see `docs/checks.md`) since the
Service was created. `evidence.controller_present` records whether an
aws-load-balancer-controller-ish Deployment exists (name-substring match, same style
as `eks_ebs_csi.py`) for diagnostic context — it does not gate whether the finding
fires: in this mock environment (k3s with ServiceLB disabled, DECISIONS D6, and no
real cloud-provider integration, D7) a `type: LoadBalancer` Service never gets an
external IP from anything, controller or not, so gating on controller-absence would
under-detect the same real-AWS symptom one more layer away from the controller's own
CrashLoop/error state.

Ingress resources are explicitly out of scope — SPEC lists "Ingress/Service type
LoadBalancer" together, but no Ingress support exists in `k8s_snapshot.py`/
`k8s_collector.py` yet and adding it is a larger, separate change; Service-type-
LoadBalancer is the primary, simpler signal and is what the live scenario exercises.

Per DECISIONS D14, this check's negative/"controller present and working" case is
unit-tested only — see `eks_ebs_csi.py`'s docstring for the same reasoning.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from kdiag.checks.base import Snapshot
from kdiag.collectors.k8s_snapshot import ClusterSnapshot
from kdiag.config import settings
from kdiag.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "eks.lb_controller"
DOCS_LINK = "docs/checks.md#ekslbcontroller"
_LB_CONTROLLER_NAME_SUBSTRING = "aws-load-balancer-controller"


def _lb_controller_present(cluster: ClusterSnapshot) -> bool:
    return any(_LB_CONTROLLER_NAME_SUBSTRING in w.name.lower() for w in cluster.workloads)


class EksLbControllerCheck:
    id = CHECK_ID
    title = "LoadBalancer Service never provisioned an external address"
    category = Category.EKS_ADDONS

    def run(self, snapshot: Snapshot) -> list[Finding]:
        controller_present = _lb_controller_present(snapshot.cluster)
        now = datetime.now(UTC)
        grace_period = timedelta(seconds=settings.lb_grace_period_s)

        findings: list[Finding] = []
        for svc in snapshot.cluster.services:
            if svc.type != "LoadBalancer" or svc.load_balancer_ingress_count > 0:
                continue
            if svc.creation_timestamp is None:
                continue
            age = now - svc.creation_timestamp
            if age < grace_period:
                continue

            resource = ResourceRef(kind="Service", namespace=svc.namespace, name=svc.name)
            evidence: dict[str, object] = {
                "controller_present": controller_present,
                "age_seconds": int(age.total_seconds()),
                "grace_period_seconds": settings.lb_grace_period_s,
            }
            findings.append(
                Finding(
                    id=Finding.make_id(CHECK_ID, resource),
                    check_id=CHECK_ID,
                    title=self.title,
                    severity=Severity.MEDIUM,
                    category=self.category,
                    resource=resource,
                    evidence=evidence,
                    probable_cause=(
                        f"Service '{svc.namespace}/{svc.name}' is type LoadBalancer but has had "
                        f"no external address for over {settings.lb_grace_period_s}s — "
                        + (
                            "an aws-load-balancer-controller Deployment is present but hasn't "
                            "provisioned one (check its logs for errors)."
                            if controller_present
                            else "no aws-load-balancer-controller Deployment was found in the "
                            "cluster to provision one."
                        )
                    ),
                    remediation=(
                        "Install/fix the AWS Load Balancer Controller add-on "
                        "(`eksctl create addon --name aws-load-balancer-controller` or the Helm "
                        "chart) and check `kubectl describe svc` events and the controller's "
                        "logs for provisioning errors (IAM permissions, subnet tags, quota)."
                    ),
                    docs_link=DOCS_LINK,
                    timestamp=datetime.now(UTC),
                )
            )
        return findings


check = EksLbControllerCheck()
