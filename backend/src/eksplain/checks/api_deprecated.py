"""api.deprecated — detects deprecated API versions still being served.

Two detection paths:

1. **CRD-based (live-tested)**: inspects CustomResourceDefinitions in the cluster
   for any served version with `deprecated: true` (`apiextensions.k8s.io/v1`
   `CustomResourceDefinition.spec.versions[].deprecated` /
   `.deprecationWarning` — a real, generic Kubernetes CRD feature). This is the only
   path wired into `run()` and the only one exercised by the live e2e scenario,
   because most legacy *built-in* deprecated GVKs (e.g. `extensions/v1beta1`,
   `batch/v1beta1` CronJob, `policy/v1beta1` PodDisruptionBudget) are fully REMOVED
   by current k8s versions, not just deprecated-but-working — applying them would
   simply fail with "no matches for kind", proving nothing live.

2. **Static built-in GVK table (unit-tested only, NOT wired into `run()`)**:
   `KNOWN_DEPRECATED_BUILTIN_GVKS` below is a scaffold for future best-effort
   coverage against a real EKS cluster, where some of these GVKs may still be
   served-but-deprecated on an older minor version. Wiring it in live would require
   generic cluster-wide object discovery (listing every resource type via API
   discovery, not just the fixed list `k8s_collector.py` currently targets) — out of
   scope for now. Covered by `tests/unit/test_api_deprecated.py`'s table-shape
   assertions, not by a live scenario (same split as `eks.ebs_csi`/`eks.lb_controller`).

Category: `workload` (reused rather than adding a new `Category` enum member — a
cluster-wide API-surface warning doesn't cleanly fit any more specific existing
category, but doesn't carry enough weight on its own to justify widening the core,
mypy-strict `models.py` enum for one check).
"""

from __future__ import annotations

from datetime import UTC, datetime

from eksplain.checks.base import Snapshot
from eksplain.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "api.deprecated"
DOCS_LINK = "docs/checks.md#apideprecated"

# Scaffold only — see module docstring point 2. Not read by `run()`.
KNOWN_DEPRECATED_BUILTIN_GVKS: dict[tuple[str, str], str] = {
    ("extensions/v1beta1", "Ingress"): "removed in v1.22; use networking.k8s.io/v1 Ingress",
    ("extensions/v1beta1", "Deployment"): "removed in v1.16; use apps/v1 Deployment",
    ("extensions/v1beta1", "DaemonSet"): "removed in v1.16; use apps/v1 DaemonSet",
    ("extensions/v1beta1", "ReplicaSet"): "removed in v1.16; use apps/v1 ReplicaSet",
    ("extensions/v1beta1", "NetworkPolicy"): "removed in v1.16; use networking.k8s.io/v1",
    ("apps/v1beta1", "Deployment"): "removed in v1.16; use apps/v1 Deployment",
    ("apps/v1beta2", "Deployment"): "removed in v1.16; use apps/v1 Deployment",
    ("batch/v1beta1", "CronJob"): "removed in v1.25; use batch/v1 CronJob",
    ("policy/v1beta1", "PodDisruptionBudget"): "removed in v1.25; use policy/v1",
    ("policy/v1beta1", "PodSecurityPolicy"): "removed in v1.25, no replacement (PSP retired)",
    ("networking.k8s.io/v1beta1", "Ingress"): "removed in v1.22; use networking.k8s.io/v1",
    (
        "rbac.authorization.k8s.io/v1beta1",
        "Role",
    ): "removed in v1.22; use rbac.authorization.k8s.io/v1",
    ("storage.k8s.io/v1beta1", "CSIDriver"): "removed in v1.22; use storage.k8s.io/v1",
}


class ApiDeprecatedCheck:
    id = CHECK_ID
    title = "Deprecated API version still served"
    category = Category.WORKLOAD

    def run(self, snapshot: Snapshot) -> list[Finding]:
        findings: list[Finding] = []
        for crd in snapshot.cluster.crds:
            served_versions = [v.name for v in crd.versions if v.served]
            deprecated = [v for v in crd.versions if v.served and v.deprecated]
            if deprecated:
                version = deprecated[0]
                resource = ResourceRef(kind="CustomResourceDefinition", name=crd.name)
                evidence: dict[str, object] = {
                    "crd": crd.name,
                    "group": crd.group,
                    "kind": crd.kind,
                    "deprecated_version": version.name,
                    "deprecated_versions": [v.name for v in deprecated],
                    "deprecation_warning": version.deprecation_warning,
                    "served_versions": served_versions,
                    "example_instance_count": version.example_instance_count,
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
                            f"CustomResourceDefinition '{crd.name}' still serves version "
                            f"'{', '.join(v.name for v in deprecated)}' of "
                            f"{crd.group}/{crd.kind}, marked deprecated."
                            + (
                                f" ({version.deprecation_warning})"
                                if version.deprecation_warning
                                else ""
                            )
                        ),
                        remediation=(
                            "Migrate clients and existing custom resource manifests to a newer, "
                            "non-deprecated served version, then stop serving the deprecated "
                            "version in the CRD's `spec.versions`."
                        ),
                        docs_link=DOCS_LINK,
                        timestamp=datetime.now(UTC),
                    )
                )
        return findings


check = ApiDeprecatedCheck()
