"""eks.irsa — detects a ServiceAccount annotated for IRSA (IAM Roles for Service
Accounts) whose `eks.amazonaws.com/role-arn` points at an IAM role that does not
exist.

Detection: for each ServiceAccount with that annotation, look up its IAM role
existence result in `AwsSnapshot.iam_roles` (populated by `aws_collector.py` /
`runner.py` — the runner extracts every such ARN from the `ClusterSnapshot` before
calling the AWS collector, since the AWS collector has no visibility into k8s
objects on its own; see `eksplain.collectors.k8s_snapshot.IRSA_ROLE_ARN_ANNOTATION` and
`runner.py`'s `_execute`). If the ARN was looked up and does not exist => finding. If
the ARN was never looked up for any reason (e.g. the runner's extraction missed it,
or AWS was unreachable) this soft-degrades to "no finding" rather than guessing — a
missing lookup result is not treated as "role missing".

Trust-policy inspection (does the role's trust policy actually allow this cluster's
OIDC provider to assume it) is explicitly out of scope: a missing role
is the primary signal.
"""

from __future__ import annotations

from datetime import UTC, datetime

from eksplain.checks.base import Snapshot
from eksplain.collectors.k8s_snapshot import IRSA_ROLE_ARN_ANNOTATION
from eksplain.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "eks.irsa"
DOCS_LINK = "docs/checks.md#eksirsa"


def _account(arn: str) -> str | None:
    parts = arn.split(":")
    return parts[4] if len(parts) > 5 else None


class EksIrsaCheck:
    id = CHECK_ID
    title = "IRSA ServiceAccount references a missing IAM role"
    category = Category.EKS_AUTH

    def run(self, snapshot: Snapshot) -> list[Finding]:
        if snapshot.aws is None:
            return []
        findings: list[Finding] = []
        cluster = snapshot.aws.cluster
        cluster_account = _account(cluster.arn) if cluster else None
        for sa in snapshot.cluster.service_accounts:
            role_arn = sa.annotations.get(IRSA_ROLE_ARN_ANNOTATION)
            if role_arn is None:
                continue
            # GetRole only sees this account's roles, so the answer for another one is void.
            if cluster_account and _account(role_arn) not in (None, cluster_account):
                continue
            role_info = snapshot.aws.iam_roles.get(role_arn)
            if role_info is None or role_info.exists:
                continue  # not looked up (soft-degrade) or confirmed to exist

            resource = ResourceRef(kind="ServiceAccount", namespace=sa.namespace, name=sa.name)
            evidence: dict[str, object] = {"role_arn": role_arn}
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
                        f"ServiceAccount '{sa.namespace}/{sa.name}' is annotated with IRSA role "
                        f"'{role_arn}', but that IAM role does not exist — pods using this "
                        "ServiceAccount cannot assume an AWS identity."
                    ),
                    remediation=(
                        "Create the missing IAM role (with a trust policy for this cluster's "
                        "OIDC provider) or fix the `eks.amazonaws.com/role-arn` annotation to "
                        "point at an existing role."
                    ),
                    docs_link=DOCS_LINK,
                    timestamp=datetime.now(UTC),
                )
            )
        return findings


check = EksIrsaCheck()
