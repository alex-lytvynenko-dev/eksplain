"""Snapshots carry their own collection time, and the check uses it as "today", so none
of these tests depend on the current date."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from helpers import load_aws_snapshot

from eksplain.checks.base import Snapshot
from eksplain.checks.eks_version import EKS_SUPPORT_CALENDAR, EKS_SUPPORT_CALENDAR_SOURCE, check
from eksplain.collectors.aws_snapshot import (
    AddonInfo,
    AwsSnapshot,
    EksClusterInfo,
    VersionSupportInfo,
)
from eksplain.collectors.k8s_snapshot import ClusterSnapshot
from eksplain.models import Finding, Severity

_EMPTY_CLUSTER = ClusterSnapshot(k8s_version="v1.27.0", collected_at=datetime.now(UTC))
_TODAY = date(2026, 12, 25)


def _run(aws: AwsSnapshot | None) -> list[Finding]:
    return check.run(Snapshot(cluster=_EMPTY_CLUSTER, aws=aws))


def _aws(
    version: str,
    support: VersionSupportInfo | None = None,
    addons: list[AddonInfo] | None = None,
    today: date = _TODAY,
) -> AwsSnapshot:
    return AwsSnapshot(
        cluster=EksClusterInfo(name="prod", version=version, status="ACTIVE", arn="arn"),
        version_support=support,
        addons=addons,
        collected_at=datetime(today.year, today.month, today.day, 12, tzinfo=UTC),
    )


def _addon_findings(installed: str | None, compatible: list[str] | None) -> list[Finding]:
    addon = AddonInfo(name="vpc-cni", version=installed, compatible_versions=compatible)
    return _run(_aws("1.36", addons=[addon]))


def test_real_cluster_in_extended_support_with_outdated_addon() -> None:
    findings = _run(load_aws_snapshot("eks_version_positive_aws"))

    assert [(f.resource.kind, f.resource.name, f.severity) for f in findings] == [
        ("EksCluster", "prod", Severity.HIGH),
        ("EksAddon", "prod/vpc-cni", Severity.HIGH),
    ]
    cluster, addon = findings
    assert cluster.evidence["standard_support_end"] == "2026-12-02"
    assert cluster.evidence["extended_support_end"] == "2027-12-02"
    assert cluster.evidence["days_remaining"] == -23
    assert "AWS" in str(cluster.evidence["support_data_source"])
    assert "costs extra" in cluster.remediation
    assert "after it ends (2027-12-02) AWS upgrades the control plane" in cluster.remediation
    assert addon.evidence["min_compatible_version"] == "v1.19.0-eksbuild.1"


def test_real_healthy_cluster_is_clean() -> None:
    assert _run(load_aws_snapshot("eks_version_clean_aws")) == []


def test_no_aws_snapshot_soft_degrades_to_no_findings() -> None:
    assert _run(None) == []


# --- Cluster version, fallback table -------------------------------------------------


def test_built_in_table_matches_the_aws_release_calendar() -> None:
    """Written out a second time on purpose, so that a mistyped date fails. Source:
    https://docs.aws.amazon.com/eks/latest/userguide/kubernetes-versions.html"""
    table = {
        version: (dates.standard_end.isoformat(), dates.extended_end.isoformat())
        for version, dates in EKS_SUPPORT_CALENDAR.items()
    }
    assert table == {
        (1, 32): ("2026-03-23", "2027-03-23"),
        (1, 33): ("2026-07-29", "2027-07-29"),
        (1, 34): ("2026-12-02", "2027-12-02"),
        (1, 35): ("2027-03-27", "2028-03-27"),
        (1, 36): ("2027-08-02", "2028-08-02"),
        (1, 37): ("2027-12-01", "2028-12-01"),
    }


@pytest.mark.parametrize(
    ("version", "today", "severity"),
    [
        ("1.34", date(2026, 9, 2), None),  # 91 days left
        ("1.34", date(2026, 9, 3), Severity.MEDIUM),  # 90 days left
        ("1.34", date(2026, 12, 2), Severity.MEDIUM),  # last day
        ("1.34", date(2026, 12, 3), Severity.HIGH),
        ("1.32", _TODAY, Severity.HIGH),
        ("1.33", _TODAY, Severity.HIGH),
        ("1.35", _TODAY, None),
        ("1.37", _TODAY, None),
    ],
)
def test_built_in_table(version: str, today: date, severity: Severity | None) -> None:
    findings = _run(_aws(version, today=today))

    assert [f.severity for f in findings] == ([severity] if severity else [])
    for finding in findings:
        assert EKS_SUPPORT_CALENDAR_SOURCE in str(finding.evidence["support_data_source"])


@pytest.mark.parametrize("version", ["1.27", "1.31", "1.9", "1.27.3"])
def test_version_below_table_is_past_support_without_a_date(version: str) -> None:
    (finding,) = _run(_aws(version))

    assert finding.severity == Severity.HIGH
    assert finding.evidence["past_standard_support"] is True
    assert finding.evidence["standard_support_end"] is None
    assert finding.evidence["days_remaining"] is None


@pytest.mark.parametrize("version", ["1.38", "1.100", "2.0", "", "latest", "1", "1.x"])
def test_version_above_table_or_unparsable_is_silent(version: str) -> None:
    assert _run(_aws(version)) == []


def test_past_extended_support_text() -> None:
    (finding,) = _run(_aws("1.32", today=date(2027, 3, 24)))

    assert finding.severity == Severity.HIGH
    assert "past the end of extended support" in finding.probable_cause


# --- Cluster version, data from AWS --------------------------------------------------


def test_aws_dates_win_over_table() -> None:
    extended = VersionSupportInfo(
        version_status="STANDARD_SUPPORT", end_of_standard_support=date(2027, 12, 1)
    )
    assert _run(_aws("1.32", extended)) == []

    ending = VersionSupportInfo(end_of_standard_support=date(2027, 1, 1))
    (finding,) = _run(_aws("1.37", ending))
    assert finding.severity == Severity.MEDIUM
    assert "AWS" in str(finding.evidence["support_data_source"])


@pytest.mark.parametrize("status", ["EXTENDED_SUPPORT", "UNSUPPORTED"])
def test_aws_status_without_dates(status: str) -> None:
    (finding,) = _run(_aws("1.99", VersionSupportInfo(version_status=status)))

    assert finding.severity == Severity.HIGH
    assert finding.evidence["standard_support_end"] is None
    assert "extended support" in finding.probable_cause


def test_version_not_listed_by_aws_falls_back_to_table() -> None:
    (finding,) = _run(_aws("1.34", VersionSupportInfo()))

    assert "built-in table" in str(finding.evidence["support_data_source"])


# --- Add-ons -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("installed", "compatible"),
    [
        ("v1.9.0-eksbuild.1", ["v1.10.0-eksbuild.1"]),  # numeric, not string, order
        ("v1.12.0-eksbuild.2", ["v1.12.0-eksbuild.10", "v1.12.0-eksbuild.3"]),
        ("v1.12.0", ["v1.12.1-eksbuild.1"]),
    ],
)
def test_addon_older_than_all_compatible_versions(installed: str, compatible: list[str]) -> None:
    (finding,) = _addon_findings(installed, compatible)

    assert finding.severity == Severity.HIGH
    assert finding.resource.kind == "EksAddon"
    assert finding.evidence["min_compatible_version"] == compatible[-1]


@pytest.mark.parametrize(
    ("installed", "compatible"),
    [
        ("v1.12.0-eksbuild.1", ["v1.12.0-eksbuild.1", "v1.13.0-eksbuild.1"]),
        ("v1.12.5-eksbuild.1", ["v1.12.0-eksbuild.1", "v1.13.0-eksbuild.1"]),  # not listed
        ("v1.14.0-eksbuild.1", ["v1.12.0-eksbuild.1"]),  # newer than all
        ("v1.12.0", ["v1.12.0-eksbuild.1"]),  # build unknown
        ("build-7", ["v1.12.0-eksbuild.1"]),
        ("v1.11.0-custom.1", ["v1.12.0-eksbuild.1"]),
        ("v1.11.0-eksbuild.1", ["v1.12.0-eksbuild.1", "build-7"]),
        ("v1.11.0-eksbuild.1", []),
        ("v1.11.0-eksbuild.1", None),
        (None, ["v1.12.0-eksbuild.1"]),
    ],
)
def test_addon_not_flagged(installed: str | None, compatible: list[str] | None) -> None:
    assert _addon_findings(installed, compatible) == []


def test_addon_version_tags_are_ignored() -> None:
    aws = _aws("1.36")
    assert aws.cluster is not None
    aws.cluster.tags["eksplain.io/addon-vpc-cni-version"] = "v1.0.0-eksbuild.1"
    assert _run(aws) == []
