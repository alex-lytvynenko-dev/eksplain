"""eks.nodegroup — detects managed nodegroup health issues, from two independent
trigger conditions:

1. **Nodegroup status != ACTIVE** (`AwsSnapshot.nodegroups[].status`). Unit-fixture
   tested only: both of the mock environment's nodegroups are ACTIVE at baseline and
   moto doesn't offer a supported way to force a different status without faking
   data that would misrepresent moto's actual behaviour, so this path isn't
   exercised live (the mock environment can't honestly represent this case).
2. **k8s node label inconsistent with nodegroup**: a node's
   `eks.amazonaws.com/nodegroup` label value doesn't match the `name` of any
   nodegroup actually returned by `AwsSnapshot.nodegroups` for this cluster.
   Live-tested via `scenarios/eks.nodegroup/` (relabels the one real node to a
   nonexistent nodegroup name, restored by `cleanup.sh`).

Resource identity note: the label-mismatch finding's resource is the Node itself
(dynamic hostname, not known ahead of time) — `tests/e2e/check_scenarios.py`'s
`expected.json` matching was generalized to treat a missing/omitted resource field
as a wildcard specifically to support this.
"""

from __future__ import annotations

from datetime import UTC, datetime

from eksplain.checks.base import Snapshot
from eksplain.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "eks.nodegroup"
DOCS_LINK = "docs/checks.md#eksnodegroup"
_NODEGROUP_LABEL = "eks.amazonaws.com/nodegroup"


class EksNodegroupCheck:
    id = CHECK_ID
    title = "Managed nodegroup health issue"
    category = Category.EKS_CONTROL_PLANE

    def run(self, snapshot: Snapshot) -> list[Finding]:
        if snapshot.aws is None:
            return []
        findings: list[Finding] = []
        findings.extend(self._nodegroup_status_findings(snapshot))
        findings.extend(self._node_label_findings(snapshot))
        return findings

    def _nodegroup_status_findings(self, snapshot: Snapshot) -> list[Finding]:
        findings: list[Finding] = []
        assert snapshot.aws is not None
        for ng in snapshot.aws.nodegroups:
            # Creating, updating and deleting are normal work in progress.
            failing = ng.status not in ("ACTIVE", "CREATING", "UPDATING", "DELETING")
            if not failing and not (ng.status == "ACTIVE" and ng.health_issues):
                continue
            resource = ResourceRef(kind="EksNodegroup", name=ng.name)
            evidence: dict[str, object] = {
                "status": ng.status,
                "role_arn": ng.role_arn,
                "health_issues": ng.health_issues,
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
                        (
                            f"Managed nodegroup '{ng.name}' is in status '{ng.status}'."
                            if failing
                            else f"EKS reports a health issue for managed nodegroup '{ng.name}'."
                        )
                        + (f" {ng.health_issues[0]}" if ng.health_issues else "")
                    ),
                    remediation=(
                        "Check the nodegroup's recent update/scaling activity in the EKS "
                        "console or `aws eks describe-nodegroup`; a non-ACTIVE status usually "
                        "indicates a stuck update, scaling failure, or launch-template issue."
                    ),
                    docs_link=DOCS_LINK,
                    timestamp=datetime.now(UTC),
                )
            )
        return findings

    def _node_label_findings(self, snapshot: Snapshot) -> list[Finding]:
        findings: list[Finding] = []
        assert snapshot.aws is not None
        known_nodegroup_names = {ng.name for ng in snapshot.aws.nodegroups}
        for node in snapshot.cluster.nodes:
            label_value = node.labels.get(_NODEGROUP_LABEL)
            if label_value is None or label_value in known_nodegroup_names:
                continue
            resource = ResourceRef(kind="Node", name=node.name, uid=node.uid)
            evidence: dict[str, object] = {
                "node_nodegroup_label": label_value,
                "known_nodegroup_names": sorted(known_nodegroup_names),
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
                        f"Node '{node.name}' is labelled {_NODEGROUP_LABEL}={label_value!r}, "
                        "which does not match any nodegroup EKS actually reports for this "
                        "cluster — the label is stale or the node was not provisioned by a "
                        "managed nodegroup."
                    ),
                    remediation=(
                        "Investigate how this node joined the cluster; if it's a leftover from "
                        "a deleted/renamed nodegroup, drain and remove it. If it's legitimate "
                        "(e.g. self-managed), correct or remove the misleading label."
                    ),
                    docs_link=DOCS_LINK,
                    timestamp=datetime.now(UTC),
                )
            )
        return findings


check = EksNodegroupCheck()
