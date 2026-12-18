"""eks.version — detects an EKS cluster control-plane version past (or near) end of
standard support, and add-ons whose seeded version is incompatible with the cluster's
minor version (DECISIONS D22).

Two independent signals, both read from `AwsSnapshot.cluster` (no k8s-side data
needed):

1. **Cluster version vs. a static EOL/near-EOL table** (`EKS_STANDARD_SUPPORT_END`
   below): if the cluster's minor version's documented standard-support end date is
   in the past, severity `high` ("past standard support"); if it's within
   `_NEAR_EOL_WINDOW_DAYS` (90) of ending, severity `medium` ("approaching end of
   standard support"). A minor version not in the table is skipped (no finding) —
   the table isn't meant to be exhaustive back to EKS's oldest ever-supported
   version, only common, recent-enough ones.
2. **Add-on version vs. a static per-minor-version compatibility table**
   (`ADDON_MIN_COMPATIBLE_VERSION` below): per DECISIONS D18, add-on versions are
   read from `AwsSnapshot.cluster.tags` (`kdiag.io/addon-<name>-version`), not a real
   `DescribeAddon` call (moto doesn't implement the addon API). An add-on whose
   seeded version is older than the documented minimum compatible version for the
   cluster's minor version is flagged `high`.

One Finding per issue (DECISIONS D22): the cluster-version signal and each
incompatible add-on get their own Finding/resource, rather than being rolled into a
single Finding with multiple evidence entries — simpler resource identity per issue,
and lets the frontend/health-score treat each independently.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from kdiag.checks.base import Snapshot
from kdiag.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "eks.version"
DOCS_LINK = "docs/checks.md#eksversion"
_NEAR_EOL_WINDOW_DAYS = 90

# Documented assumption, NOT canonical AWS data (DECISIONS D22): approximate EKS
# standard-support end dates per minor version, modelled on AWS's public ~14-month
# standard-support window per minor version (illustrative dates for this mock
# environment, not sourced from AWS's actual published EOL calendar).
EKS_STANDARD_SUPPORT_END: dict[str, date] = {
    "1.23": date(2023, 10, 11),
    "1.24": date(2024, 1, 31),
    "1.25": date(2024, 5, 1),
    "1.26": date(2024, 11, 26),
    "1.27": date(2024, 7, 24),
    "1.28": date(2025, 3, 9),
    "1.29": date(2025, 7, 9),
    "1.30": date(2025, 11, 26),
    "1.31": date(2026, 1, 29),
    "1.32": date(2026, 6, 28),
    "1.33": date(2026, 10, 30),
}

# Documented assumption, NOT canonical AWS compatibility data (DECISIONS D22): the
# minimum add-on version considered compatible with a given cluster minor version.
# Modelled loosely on the real vpc-cni/coredns/kube-proxy release cadence, not an
# authoritative AWS compatibility matrix.
ADDON_MIN_COMPATIBLE_VERSION: dict[str, dict[str, str]] = {
    "1.27": {
        "vpc-cni": "v1.14.0",
        "coredns": "v1.10.1",
        "kube-proxy": "v1.27.1",
    },
    "1.28": {
        "vpc-cni": "v1.15.0",
        "coredns": "v1.10.1",
        "kube-proxy": "v1.28.1",
    },
    "1.29": {
        "vpc-cni": "v1.16.0",
        "coredns": "v1.11.1",
        "kube-proxy": "v1.29.0",
    },
    "1.30": {
        "vpc-cni": "v1.18.0",
        "coredns": "v1.11.1",
        "kube-proxy": "v1.30.0",
    },
}


def _minor_version(version: str) -> str:
    """"1.27" -> "1.27"; tolerates a trailing patch component like "1.27.3"."""
    parts = version.split(".")
    return ".".join(parts[:2])


def _parse_addon_version(version: str) -> tuple[int, ...]:
    """"v1.12.0-eksbuild.1" -> (1, 12, 0). Ignores the `-eksbuild.N` build suffix;
    an unparsable component is dropped rather than raising, so a surprising version
    string degrades to "shortest/oldest possible" instead of crashing the check."""
    core = version.lstrip("vV").split("-")[0]
    numbers: list[int] = []
    for part in core.split("."):
        if part.isdigit():
            numbers.append(int(part))
        else:
            break
    return tuple(numbers)


class EksVersionCheck:
    id = CHECK_ID
    title = "EKS cluster or add-on version issue"
    category = Category.EKS_CONTROL_PLANE

    def run(self, snapshot: Snapshot) -> list[Finding]:
        if snapshot.aws is None or snapshot.aws.cluster is None:
            return []
        cluster = snapshot.aws.cluster
        minor = _minor_version(cluster.version)
        findings: list[Finding] = []

        eol_date = EKS_STANDARD_SUPPORT_END.get(minor)
        if eol_date is not None:
            today = datetime.now(UTC).date()
            days_remaining = (eol_date - today).days
            if days_remaining < 0 or days_remaining <= _NEAR_EOL_WINDOW_DAYS:
                past_support = days_remaining < 0
                resource = ResourceRef(kind="EksCluster", name=cluster.name)
                evidence: dict[str, object] = {
                    "cluster_version": cluster.version,
                    "standard_support_end": eol_date.isoformat(),
                    "days_remaining": days_remaining,
                    "past_standard_support": past_support,
                }
                findings.append(
                    Finding(
                        id=Finding.make_id(CHECK_ID, resource),
                        check_id=CHECK_ID,
                        title=self.title,
                        severity=Severity.HIGH if past_support else Severity.MEDIUM,
                        category=self.category,
                        resource=resource,
                        evidence=evidence,
                        probable_cause=(
                            f"EKS cluster '{cluster.name}' is on version {cluster.version}, which "
                            + (
                                f"is past its documented standard-support end date "
                                f"({eol_date.isoformat()})."
                                if past_support
                                else f"reaches end of standard support on {eol_date.isoformat()}."
                            )
                        ),
                        remediation=(
                            "Plan an EKS version upgrade (`eksctl upgrade cluster` or the AWS "
                            "console/CLI `UpdateClusterVersion`) before extended support costs "
                            "apply or the version is fully unsupported."
                        ),
                        docs_link=DOCS_LINK,
                        timestamp=datetime.now(UTC),
                    )
                )

        min_versions = ADDON_MIN_COMPATIBLE_VERSION.get(minor, {})
        for addon_name, min_version in min_versions.items():
            tag_key = f"kdiag.io/addon-{addon_name}-version"
            actual_version = cluster.tags.get(tag_key)
            if actual_version is None:
                continue
            if _parse_addon_version(actual_version) >= _parse_addon_version(min_version):
                continue
            resource = ResourceRef(kind="EksAddon", name=f"{cluster.name}/{addon_name}")
            evidence = {
                "addon": addon_name,
                "addon_version": actual_version,
                "min_compatible_version": min_version,
                "cluster_version": cluster.version,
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
                        f"Add-on '{addon_name}' is at version {actual_version}, older than the "
                        f"documented minimum ({min_version}) compatible with cluster version "
                        f"{cluster.version}."
                    ),
                    remediation=(
                        f"Upgrade the '{addon_name}' add-on to at least {min_version} "
                        "(`eksctl update addon` / AWS console-managed add-on update, or the "
                        "equivalent self-managed manifest bump)."
                    ),
                    docs_link=DOCS_LINK,
                    timestamp=datetime.now(UTC),
                )
            )

        return findings


check = EksVersionCheck()
