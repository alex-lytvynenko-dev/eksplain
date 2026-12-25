"""eks.version — detects an EKS cluster control-plane version past (or near) the end of
standard support, and managed add-ons too old for the cluster's version.

Two independent signals, both read from `AwsSnapshot`:

1. **Cluster version.** The support status and dates come from DescribeClusterVersions
   (`AwsSnapshot.version_support`). If that was not collected, or AWS returned neither a
   status nor an end date for the version, the built-in `EKS_SUPPORT_CALENDAR` is used.
   The two sources are never mixed, and evidence `support_data_source` names the one
   used. Past standard support is `high`; within `_NEAR_EOL_WINDOW_DAYS` (90) of its end
   is `medium`. With the built-in calendar, a version older than its oldest entry is
   past standard support (`high`, no date given), and a version newer than it, or one
   that cannot be parsed, gives no finding.
2. **Add-on versions.** An installed add-on is flagged `high` only if it is older than
   every version DescribeAddonVersions lists as compatible with the cluster's version.
   If data is missing or any version involved cannot be parsed, there is no finding.
   Self-managed add-ons are not in ListAddons, so they are not covered.

"Today" is the day the snapshot was collected, which keeps the check a pure function of
the snapshot.

One Finding per issue: the cluster-version signal and each
incompatible add-on get their own Finding/resource, rather than being rolled into a
single Finding with multiple evidence entries — simpler resource identity per issue,
and lets the frontend/health-score treat each independently.
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from typing import NamedTuple

from eksplain.checks.base import Snapshot
from eksplain.collectors.aws_snapshot import AddonInfo, AwsSnapshot, EksClusterInfo
from eksplain.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "eks.version"
DOCS_LINK = "docs/checks.md#eksversion"
_NEAR_EOL_WINDOW_DAYS = 90


class SupportDates(NamedTuple):
    standard_end: date
    extended_end: date


# Fallback for when AWS did not supply the dates. Copied from the "Amazon EKS Kubernetes
# release calendar" (UTC dates), read on 2026-12-25. AWS no longer lists older versions.
EKS_SUPPORT_CALENDAR_SOURCE = (
    "https://docs.aws.amazon.com/eks/latest/userguide/kubernetes-versions.html"
)
EKS_SUPPORT_CALENDAR_READ_ON = date(2026, 12, 25)
EKS_SUPPORT_CALENDAR: dict[tuple[int, int], SupportDates] = {
    (1, 32): SupportDates(date(2026, 3, 23), date(2027, 3, 23)),
    (1, 33): SupportDates(date(2026, 7, 29), date(2027, 7, 29)),
    (1, 34): SupportDates(date(2026, 12, 2), date(2027, 12, 2)),
    (1, 35): SupportDates(date(2027, 3, 27), date(2028, 3, 27)),
    (1, 36): SupportDates(date(2027, 8, 2), date(2028, 8, 2)),
    (1, 37): SupportDates(date(2027, 12, 1), date(2028, 12, 1)),
}

_SOURCE_AWS = "AWS (DescribeClusterVersions)"
_SOURCE_BUILT_IN = (
    f"built-in table, read on {EKS_SUPPORT_CALENDAR_READ_ON.isoformat()} "
    f"from {EKS_SUPPORT_CALENDAR_SOURCE}"
)

_CLUSTER_VERSION = re.compile(r"v?(\d+)\.(\d+)(?:\.\d+)?", re.ASCII)
_ADDON_VERSION = re.compile(r"v?(\d+)\.(\d+)\.(\d+)(?:-eksbuild\.(\d+))?", re.ASCII)


class _Support(NamedTuple):
    source: str
    status: str | None = None
    standard_end: date | None = None
    extended_end: date | None = None
    older_than_calendar: bool = False


class _AddonVersion(NamedTuple):
    core: tuple[int, int, int]
    build: int | None


def _parse_cluster_version(version: str) -> tuple[int, int] | None:
    """ "1.27" or "1.27.3" -> (1, 27); None if it is not a version."""
    match = _CLUSTER_VERSION.fullmatch(version)
    return (int(match[1]), int(match[2])) if match else None


def _parse_addon_version(version: str) -> _AddonVersion | None:
    """ "v1.12.0-eksbuild.1" -> ((1, 12, 0), 1); None for any other scheme."""
    match = _ADDON_VERSION.fullmatch(version)
    if match is None:
        return None
    build = int(match[4]) if match[4] is not None else None
    return _AddonVersion((int(match[1]), int(match[2]), int(match[3])), build)


def _is_older(a: _AddonVersion, b: _AddonVersion) -> bool:
    """False when the order is unknown: same version, but a build number is missing."""
    if a.core != b.core:
        return a.core < b.core
    return a.build is not None and b.build is not None and a.build < b.build


def _resolve_support(aws: AwsSnapshot, cluster: EksClusterInfo) -> _Support | None:
    info = aws.version_support
    if info is not None and (info.version_status or info.end_of_standard_support):
        return _Support(
            source=_SOURCE_AWS,
            status=info.version_status,
            standard_end=info.end_of_standard_support,
            extended_end=info.end_of_extended_support,
        )
    version = _parse_cluster_version(cluster.version)
    if version is None:
        return None
    if version < min(EKS_SUPPORT_CALENDAR):
        return _Support(source=_SOURCE_BUILT_IN, older_than_calendar=True)
    dates = EKS_SUPPORT_CALENDAR.get(version)
    if dates is None:
        return None
    return _Support(
        source=_SOURCE_BUILT_IN,
        standard_end=dates.standard_end,
        extended_end=dates.extended_end,
    )


def _snapshot_day(aws: AwsSnapshot) -> date:
    collected_at = aws.collected_at
    if collected_at.tzinfo is None:
        return collected_at.date()
    return collected_at.astimezone(UTC).date()


def _cluster_finding(aws: AwsSnapshot, cluster: EksClusterInfo) -> Finding | None:
    support = _resolve_support(aws, cluster)
    if support is None:
        return None
    today = _snapshot_day(aws)
    standard_end, extended_end = support.standard_end, support.extended_end
    days_remaining = (standard_end - today).days if standard_end else None
    past_standard = (
        support.older_than_calendar
        or support.status in {"EXTENDED_SUPPORT", "UNSUPPORTED"}
        or (days_remaining is not None and days_remaining < 0)
    )
    if not past_standard and (days_remaining is None or days_remaining > _NEAR_EOL_WINDOW_DAYS):
        return None
    past_extended = support.status == "UNSUPPORTED" or (
        extended_end is not None and extended_end < today
    )

    subject = f"EKS cluster '{cluster.name}' is on version {cluster.version}, which "
    on_extended_end = f" ({extended_end.isoformat()})" if extended_end else ""
    if support.older_than_calendar:
        oldest = ".".join(map(str, min(EKS_SUPPORT_CALENDAR)))
        cause = (
            f"is past standard support: it is older than {oldest}, the oldest version in the "
            "AWS release calendar."
        )
        action = (
            "Upgrade the cluster. Extended support costs extra, and after it ends AWS upgrades "
            "the control plane automatically."
        )
    elif past_extended:
        cause = "is past the end of extended support."
        action = (
            "Upgrade the cluster now. After extended support ends, AWS upgrades the control "
            "plane automatically, at a time you do not choose."
        )
    elif past_standard:
        # The status alone can say so, without a date or slightly ahead of it.
        ended = (
            f" (ended {standard_end.isoformat()})" if standard_end and standard_end <= today else ""
        )
        cause = f"is past the end of standard support{ended} and in extended support."
        action = (
            "Upgrade the cluster. Extended support costs extra, and after it ends"
            f"{on_extended_end} AWS upgrades the control plane automatically."
        )
    else:
        assert standard_end is not None
        cause = f"reaches the end of standard support on {standard_end.isoformat()}."
        action = (
            "Upgrade the cluster before that date. After it, the cluster enters extended "
            "support, which costs extra, or, if its upgrade policy is STANDARD, AWS upgrades "
            "the control plane automatically."
        )

    resource = ResourceRef(kind="EksCluster", name=cluster.name)
    evidence: dict[str, object] = {
        "cluster_version": cluster.version,
        "version_status": support.status,
        "standard_support_end": standard_end.isoformat() if standard_end else None,
        "extended_support_end": extended_end.isoformat() if extended_end else None,
        "days_remaining": days_remaining,
        "past_standard_support": past_standard,
        "support_data_source": support.source,
    }
    return Finding(
        id=Finding.make_id(CHECK_ID, resource),
        check_id=CHECK_ID,
        title=EksVersionCheck.title,
        severity=Severity.HIGH if past_standard else Severity.MEDIUM,
        category=EksVersionCheck.category,
        resource=resource,
        evidence=evidence,
        probable_cause=subject + cause,
        remediation=(
            f"{action} Use `eksctl upgrade cluster`, the AWS console or `UpdateClusterVersion`."
        ),
        docs_link=DOCS_LINK,
        timestamp=datetime.now(UTC),
    )


def _oldest_compatible_if_outdated(addon: AddonInfo) -> str | None:
    """The oldest version AWS lists as compatible, if the installed one is older than
    every listed version. None if it is not, or if that cannot be established."""
    if addon.version is None or not addon.compatible_versions:
        return None
    installed = _parse_addon_version(addon.version)
    if installed is None:
        return None
    listed: list[tuple[_AddonVersion, str]] = []
    for text in addon.compatible_versions:
        parsed = _parse_addon_version(text)
        if parsed is None or not _is_older(installed, parsed):
            return None
        listed.append((parsed, text))
    return min(listed, key=lambda item: (item[0].core, item[0].build or 0))[1]


def _addon_finding(cluster: EksClusterInfo, addon: AddonInfo) -> Finding | None:
    oldest_compatible = _oldest_compatible_if_outdated(addon)
    if oldest_compatible is None:
        return None
    resource = ResourceRef(kind="EksAddon", name=f"{cluster.name}/{addon.name}")
    return Finding(
        id=Finding.make_id(CHECK_ID, resource),
        check_id=CHECK_ID,
        title=EksVersionCheck.title,
        severity=Severity.HIGH,
        category=EksVersionCheck.category,
        resource=resource,
        evidence={
            "addon": addon.name,
            "addon_version": addon.version,
            "min_compatible_version": oldest_compatible,
            "cluster_version": cluster.version,
        },
        probable_cause=(
            f"Add-on '{addon.name}' is at version {addon.version}, older than every version AWS "
            f"lists as compatible with cluster version {cluster.version} (the oldest is "
            f"{oldest_compatible})."
        ),
        remediation=(
            f"Update the '{addon.name}' add-on to a compatible version (`eksctl update addon`, "
            "the AWS console or `UpdateAddon`). To list them, run `aws eks "
            f"describe-addon-versions --addon-name {addon.name} "
            f"--kubernetes-version {cluster.version}`."
        ),
        docs_link=DOCS_LINK,
        timestamp=datetime.now(UTC),
    )


class EksVersionCheck:
    id = CHECK_ID
    title = "EKS cluster or add-on version issue"
    category = Category.EKS_CONTROL_PLANE

    def run(self, snapshot: Snapshot) -> list[Finding]:
        aws = snapshot.aws
        if aws is None or aws.cluster is None:
            return []
        cluster = aws.cluster
        candidates = [
            _cluster_finding(aws, cluster),
            *(_addon_finding(cluster, addon) for addon in aws.addons or []),
        ]
        return [finding for finding in candidates if finding is not None]


check = EksVersionCheck()
