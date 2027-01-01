"""eks.auth — detects a malformed or incomplete `kube-system/aws-auth` ConfigMap:
the primary mechanism EKS uses to map IAM roles to Kubernetes RBAC identities (access
entries are AWS's newer alternative, not modelled in this mock environment — see
module docstring note below).

Detection:
  - The `aws-auth` ConfigMap is missing entirely => finding (nothing can authenticate
    as a node or any mapped IAM principal).
  - Its `data.mapRoles` value fails to parse as YAML, or doesn't parse to a list =>
    finding ("malformed").
  - It parses fine, but is missing a `rolearn` entry for any of the EKS cluster's
    currently `ACTIVE` managed nodegroups' IAM role ARNs (cross-checked against
    `AwsSnapshot.nodegroups`) => finding ("missing node role mapping"). A nodegroup
    that isn't ACTIVE is skipped for this cross-check (its own health is
    `eks.nodegroup`'s concern, not this check's).

One Finding per scan referencing the ConfigMap itself (not one per missing role) —
all the missing-role ARNs are listed in `evidence.missing_role_arns`, since they're
all symptoms of the same root object being wrong.

Access entries: with authentication mode `API` the ConfigMap is not used, and this
check reports nothing. With `API_AND_CONFIG_MAP`, managed nodegroups get access entries,
so only a ConfigMap that cannot be parsed is reported. A failed read of the ConfigMap
(for example a 403) is never reported as a missing one.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import yaml

from eksplain.checks.base import Snapshot
from eksplain.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "eks.auth"
DOCS_LINK = "docs/checks.md#eksauth"
_NAMESPACE = "kube-system"
_NAME = "aws-auth"


def _active_nodegroup_role_arns(snapshot: Snapshot) -> list[str]:
    if snapshot.aws is None:
        return []
    return [ng.role_arn for ng in snapshot.aws.nodegroups if ng.status == "ACTIVE" and ng.role_arn]


class EksAuthCheck:
    id = CHECK_ID
    title = "aws-auth ConfigMap misconfigured"
    category = Category.EKS_AUTH

    def run(self, snapshot: Snapshot) -> list[Finding]:
        if snapshot.aws is None or snapshot.aws.cluster is None:
            return []

        mode = snapshot.aws.cluster.authentication_mode
        if mode == "API" or snapshot.cluster.aws_auth_unreadable:
            return []  # aws-auth is not used, or nothing is known about it
        # With access entries on, EKS gives managed nodegroups an access entry instead of
        # an aws-auth entry, so a role that aws-auth does not list is no fault.
        uses_access_entries = mode == "API_AND_CONFIG_MAP"

        required_role_arns = _active_nodegroup_role_arns(snapshot)
        if not required_role_arns:
            return []  # nothing to cross-check against; avoid a baseless finding

        resource = ResourceRef(kind="ConfigMap", namespace=_NAMESPACE, name=_NAME)
        cm = next(
            (
                c
                for c in snapshot.cluster.configmaps
                if c.name == _NAME and c.namespace == _NAMESPACE
            ),
            None,
        )
        if cm is None:
            if uses_access_entries:
                return []
            return [self._finding(resource, "aws-auth ConfigMap is missing entirely", {})]

        raw_map_roles = cm.data.get("mapRoles", "")
        try:
            parsed: Any = yaml.safe_load(raw_map_roles) or []
            if not isinstance(parsed, list):
                raise ValueError(f"mapRoles parsed to a {type(parsed).__name__}, expected a list")
        except Exception as exc:
            evidence: dict[str, object] = {"raw_map_roles": raw_map_roles, "parse_error": str(exc)}
            return [
                self._finding(resource, "aws-auth ConfigMap's mapRoles is not valid YAML", evidence)
            ]

        mapped_role_arns: set[str] = {
            str(entry["rolearn"])
            for entry in parsed
            if isinstance(entry, dict) and entry.get("rolearn")
        }
        missing = [arn for arn in required_role_arns if arn not in mapped_role_arns]
        if not missing or uses_access_entries:
            return []

        evidence = {
            "missing_role_arns": missing,
            "mapped_role_arns": sorted(mapped_role_arns),
            "required_role_arns": required_role_arns,
        }
        return [
            self._finding(
                resource,
                "aws-auth ConfigMap's mapRoles is missing an entry for an ACTIVE nodegroup's "
                "IAM role",
                evidence,
            )
        ]

    def _finding(
        self, resource: ResourceRef, probable_cause: str, evidence: dict[str, object]
    ) -> Finding:
        return Finding(
            id=Finding.make_id(CHECK_ID, resource),
            check_id=CHECK_ID,
            title=self.title,
            severity=Severity.CRITICAL,
            category=self.category,
            resource=resource,
            evidence=evidence,
            probable_cause=f"{probable_cause} — node(s) in that nodegroup may be unable to join "
            "the cluster.",
            remediation=(
                "Restore `kube-system/aws-auth`'s `mapRoles` to include an entry for every "
                "managed nodegroup's IAM role (`rolearn`, `username: "
                "system:node:{{EC2PrivateDNSName}}`, `groups: [system:bootstrappers, "
                "system:nodes]`), e.g. via `eksctl` or by hand, or migrate to EKS access "
                "entries."
            ),
            docs_link=DOCS_LINK,
            timestamp=datetime.now(UTC),
        )


check = EksAuthCheck()
