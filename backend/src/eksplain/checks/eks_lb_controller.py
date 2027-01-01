"""eks.lb_controller — detects a `type: LoadBalancer` Service with no
`status.loadBalancer.ingress` after a grace period, correlated with the
aws-load-balancer-controller's presence/absence in the cluster.

Detection: a Service with `spec.type == "LoadBalancer"` and
`status.loadBalancer.ingress` empty (`ServiceInfo.load_balancer_ingress_count == 0`)
for at least `settings.lb_grace_period_s` (default 60s, `EKSPLAIN_LB_GRACE_PERIOD_S` —
short relative to `pvc.unbound`'s 120s default, see `docs/checks.md`) since the
Service was created. `evidence.controller_present` records whether an
aws-load-balancer-controller-ish Deployment exists (name-substring match, same style
as `eks_ebs_csi.py`) for diagnostic context — it does not gate whether the finding
fires: in this mock environment (k3s with ServiceLB disabled and no
real cloud-provider integration) a `type: LoadBalancer` Service never gets an
external IP from anything, controller or not, so gating on controller-absence would
under-detect the same real-AWS symptom one more layer away from the controller's own
CrashLoop/error state.

Ingress resources are explicitly out of scope for now: no Ingress support exists in
`k8s_snapshot.py`/`k8s_collector.py` yet and adding it is a larger, separate change; Service-type-
LoadBalancer is the primary, simpler signal and is what the live scenario exercises.

this check's negative/"controller present and working" case is
unit-tested only — see `eks_ebs_csi.py`'s docstring for the same reasoning.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from eksplain.checks.base import Snapshot
from eksplain.collectors.k8s_snapshot import ClusterSnapshot
from eksplain.config import settings
from eksplain.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "eks.lb_controller"
DOCS_LINK = "docs/checks.md#ekslbcontroller"
_LB_CONTROLLER_NAME_SUBSTRING = "aws-load-balancer-controller"


def _lb_controller_present(cluster: ClusterSnapshot) -> bool:
    return any(_LB_CONTROLLER_NAME_SUBSTRING in w.name.lower() for w in cluster.workloads)


def _why(controller_present: bool, auto_mode: bool, load_balancer_class: str | None) -> str:
    if controller_present:
        return (
            "an aws-load-balancer-controller Deployment is present but has not provisioned "
            "one (check its logs for errors)."
        )
    if auto_mode:
        return "EKS Auto Mode should create it. The Service's events say why it did not."
    if load_balancer_class:
        return (
            f"it asks for load balancer class '{load_balancer_class}', and no "
            "aws-load-balancer-controller Deployment was found to serve it."
        )
    return (
        "no aws-load-balancer-controller Deployment was found, so EKS's built-in controller "
        "should create a Classic Load Balancer. The Service's events say why it did not."
    )


class EksLbControllerCheck:
    id = CHECK_ID
    title = "LoadBalancer Service never provisioned an external address"
    category = Category.EKS_ADDONS

    def run(self, snapshot: Snapshot) -> list[Finding]:
        controller_present = _lb_controller_present(snapshot.cluster)
        aws = snapshot.aws
        auto_mode = bool(aws and aws.cluster and aws.cluster.auto_mode)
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
                "auto_mode": auto_mode,
                "load_balancer_class": svc.load_balancer_class,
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
                        + _why(controller_present, auto_mode, svc.load_balancer_class)
                    ),
                    remediation=(
                        "Read the events of `kubectl describe service`. If the AWS Load "
                        "Balancer Controller runs, read its logs and check its IAM "
                        "permissions, the subnet tags and the load balancer quota."
                    ),
                    docs_link=DOCS_LINK,
                    timestamp=datetime.now(UTC),
                )
            )
        return findings


check = EksLbControllerCheck()
