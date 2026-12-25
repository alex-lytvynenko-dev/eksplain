"""Talks to AWS (boto3 `eks`/`ec2`/`iam` clients) and builds an `AwsSnapshot`.

Mock and real AWS differ by configuration only: with `EKSPLAIN_AWS_ENDPOINT_URL`
set, every client goes to that one URL (a moto server); with it unset and
`EKSPLAIN_AWS_ENABLED=true`, boto3 uses each service's default AWS endpoint and its
normal credential chain (IRSA, instance profile, env vars). The cluster described is
`EKSPLAIN_EKS_CLUSTER_NAME` (default "demo", the cluster the moto lab seeds).

The pod-level checks (pod.crashloop/pod.oomkilled/pod.pending.resources) are purely
k8s-side and don't use this collector at all. This is deliberately a thin "does it
connect" implementation — `describe_cluster` + nodegroups + subnets, plus the version
support dates and managed add-ons that eks.version needs — which the EKS checks
(eks.version, eks.cni.ip_exhaustion, eks.auth, eks.irsa, eks.nodegroup, ...) extend.

If the AWS endpoint is unreachable, misconfigured, or a core call (cluster,
nodegroups, subnets) raises, the whole snapshot collection returns None (logged as a
warning) — the runner treats `None` as "AWS unreachable" and still completes the
k8s-only checks.

The calls behind `version_support` and `addons` (DescribeClusterVersions, ListAddons,
DescribeAddon, DescribeAddonVersions) are optional: each one fails on its own, leaves
its part of the snapshot as `None` ("not collected") and never affects the rest. An
IAM role created for an earlier eksplain version lacks these permissions, and moto
does not implement the calls, so this is a normal path.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

import boto3
import structlog
from botocore.exceptions import BotoCoreError, ClientError

from eksplain.collectors.aws_snapshot import (
    AddonInfo,
    AwsSnapshot,
    EksClusterInfo,
    IamRoleInfo,
    NodegroupInfo,
    SubnetInfo,
    VersionSupportInfo,
)
from eksplain.config import settings

logger = structlog.get_logger(__name__)


def _session() -> boto3.session.Session:
    # Credentials come from the environment (AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY),
    # exactly as boto3 would pick them up against real AWS later — no hardcoded creds.
    return boto3.session.Session(region_name=settings.aws_region)


def _describe_cluster(eks: Any, cluster_name: str) -> EksClusterInfo | None:
    resp = eks.describe_cluster(name=cluster_name)
    cluster = resp["cluster"]
    return EksClusterInfo(
        name=cluster["name"],
        version=cluster["version"],
        status=cluster["status"],
        arn=cluster["arn"],
        tags=cluster.get("tags", {}),
    )


def _describe_nodegroups(eks: Any, cluster_name: str) -> list[NodegroupInfo]:
    names = eks.list_nodegroups(clusterName=cluster_name).get("nodegroups", [])
    nodegroups: list[NodegroupInfo] = []
    for name in names:
        ng = eks.describe_nodegroup(clusterName=cluster_name, nodegroupName=name)["nodegroup"]
        nodegroups.append(
            NodegroupInfo(
                name=ng["nodegroupName"],
                status=ng["status"],
                role_arn=ng.get("nodeRole"),
                subnet_ids=ng.get("subnets", []),
            )
        )
    return nodegroups


def _utc_date(value: dt.datetime | None) -> dt.date | None:
    """AWS may return a support date with any UTC offset (its CLI examples show -08:00),
    so convert before dropping the time: the calendar day is defined in UTC."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.date()
    return value.astimezone(dt.UTC).date()


def _collect_version_support(eks: Any, cluster_version: str) -> VersionSupportInfo | None:
    """Support status and dates of the cluster's version. None if not collected."""
    try:
        # `includeAll` because unsupported versions may be left out by default. The version
        # is matched here because AWS does not document how `includeAll` combines with the
        # `clusterVersions` filter.
        matches = [
            entry
            for page in eks.get_paginator("describe_cluster_versions").paginate(includeAll=True)
            for entry in page["clusterVersions"]
            if entry.get("clusterVersion") == cluster_version
            # Other cluster types (for example Outposts) have their own support status.
            and entry.get("clusterType") in ("eks", None)
        ]
        if not matches:
            return VersionSupportInfo()
        match = matches[0]
        return VersionSupportInfo(
            version_status=match.get("versionStatus"),
            end_of_standard_support=_utc_date(match.get("endOfStandardSupportDate")),
            end_of_extended_support=_utc_date(match.get("endOfExtendedSupportDate")),
        )
    except Exception as exc:
        logger.warning("eks_version_support_not_collected", error=str(exc))
        return None


def _installed_addon_version(eks: Any, cluster_name: str, addon_name: str) -> str | None:
    try:
        addon = eks.describe_addon(clusterName=cluster_name, addonName=addon_name)["addon"]
        version = addon["addonVersion"]
        return version if isinstance(version, str) else None
    except Exception as exc:
        logger.warning("eks_addon_not_collected", addon=addon_name, error=str(exc))
        return None


def _compatible_addon_versions(eks: Any, addon_name: str, cluster_version: str) -> list[str] | None:
    try:
        pages = eks.get_paginator("describe_addon_versions").paginate(
            addonName=addon_name, kubernetesVersion=cluster_version
        )
        # `compatibilities` is checked as well as the request filter, because AWS does not
        # document that the filter removes entries for other cluster versions.
        versions = [
            candidate["addonVersion"]
            for page in pages
            for addon in page["addons"]
            if addon.get("addonName") == addon_name
            for candidate in addon.get("addonVersions", [])
            if any(
                compatibility.get("clusterVersion") == cluster_version
                for compatibility in candidate.get("compatibilities", [])
            )
        ]
        if not all(isinstance(version, str) for version in versions):
            raise TypeError("addonVersion is not a string")
        return versions
    except Exception as exc:
        logger.warning("eks_addon_versions_not_collected", addon=addon_name, error=str(exc))
        return None


def _collect_addons(eks: Any, cluster_name: str, cluster_version: str) -> list[AddonInfo] | None:
    """Installed EKS-managed add-ons. None if they could not be listed; an add-on whose
    details could not be read keeps `None` in the affected field."""
    try:
        names = [
            name
            for page in eks.get_paginator("list_addons").paginate(clusterName=cluster_name)
            for name in page["addons"]
        ]
        if not all(isinstance(name, str) for name in names):
            raise TypeError("add-on name is not a string")
    except Exception as exc:
        logger.warning("eks_addons_not_collected", error=str(exc))
        return None
    return [
        AddonInfo(
            name=name,
            version=_installed_addon_version(eks, cluster_name, name),
            compatible_versions=_compatible_addon_versions(eks, name, cluster_version),
        )
        for name in names
    ]


def _describe_subnets(ec2: Any, subnet_ids: list[str]) -> list[SubnetInfo]:
    if not subnet_ids:
        return []
    resp = ec2.describe_subnets(SubnetIds=subnet_ids)
    return [
        SubnetInfo(
            subnet_id=s["SubnetId"],
            cidr_block=s.get("CidrBlock"),
            availability_zone=s.get("AvailabilityZone"),
            available_ip_address_count=s.get("AvailableIpAddressCount"),
        )
        for s in resp.get("Subnets", [])
    ]


def _role_name_from_arn(arn: str) -> str:
    """`arn:aws:iam::123456789012:role/eksplain-demo-good-role` -> `eksplain-demo-good-role`.
    IAM role ARNs always end in `role/<name>` (optionally with a path prefix before
    the name, e.g. `role/path/to/name` — only the trailing segment is the role name
    IAM's `get_role` API actually takes)."""
    return arn.rsplit("/", 1)[-1]


def _lookup_iam_roles(iam: Any, arns: list[str]) -> dict[str, IamRoleInfo]:
    """Per-ARN `iam.get_role` existence lookup (not a bulk list — the
    `eks.irsa`/`eks.auth` checks need to know about specific ARNs referenced by k8s
    objects, which the AWS side can't enumerate on its own). Any error — a real
    `NoSuchEntity` ClientError, any other AWS error, or an unexpected exception — is
    treated as "role not found" rather than raised, per the project's soft-degrade
    convention: a lookup failure must never abort the whole AWS
    snapshot, and callers (eks.irsa) can't usefully distinguish "doesn't exist" from
    "couldn't check" anyway, so folding them together is the simplest safe choice.
    Deduped by caller; a role is looked up once even if several objects reference it."""
    results: dict[str, IamRoleInfo] = {}
    for arn in arns:
        role_name = _role_name_from_arn(arn)
        try:
            iam.get_role(RoleName=role_name)
            results[arn] = IamRoleInfo(arn=arn, exists=True)
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code")
            if code != "NoSuchEntity":
                logger.warning("iam_role_lookup_failed", arn=arn, error=str(exc))
            results[arn] = IamRoleInfo(arn=arn, exists=False)
        except Exception:
            logger.warning("iam_role_lookup_failed_unexpected", arn=arn, exc_info=True)
            results[arn] = IamRoleInfo(arn=arn, exists=False)
    return results


def collect_aws_snapshot(extra_role_arns: list[str] | None = None) -> AwsSnapshot | None:
    """Sync, blocking collector entry point. Call via run_in_threadpool from async
    code (see runner.py). Returns None if AWS/moto is unreachable or misconfigured.

    `extra_role_arns`: IAM role ARNs referenced by k8s-side objects (currently:
    ServiceAccount `eks.amazonaws.com/role-arn` annotations collected by
    `k8s_collector.py`) that `eks.irsa` needs an existence check for. This collector
    has no visibility into k8s objects itself (collectors are independent — see
    `runner.py`'s `_execute`, which extracts these ARNs from the already-collected
    `ClusterSnapshot` and passes them in), so the caller is responsible for
    supplying whatever ARNs it wants looked up. Deduped here before any lookup."""
    if not settings.aws_collection_enabled:
        logger.info("aws_collector_skipped", reason="aws_collection_disabled")
        return None

    # `endpoint` is None for real AWS, so boto3 uses each service's own default
    # host; a moto server serves every service on the one configured URL.
    endpoint = settings.aws_endpoint
    cluster_name = settings.eks_cluster_name
    session = _session()
    try:
        eks = session.client("eks", endpoint_url=endpoint)
        ec2 = session.client("ec2", endpoint_url=endpoint)
        iam = session.client("iam", endpoint_url=endpoint)

        cluster = _describe_cluster(eks, cluster_name)
        if cluster is None:
            return None
        nodegroups = _describe_nodegroups(eks, cluster_name)
        # Dedupe: multiple nodegroups commonly share the same subnets, and moto's
        # EC2 DescribeSubnets mishandles a SubnetIds list containing duplicates
        # (treats a repeated ID as already-consumed and reports NotFound) —
        # verified directly against this VM's moto server. Deduping is also just
        # the right thing to do regardless of that quirk (no point asking for the
        # same subnet twice).
        subnet_ids = list(dict.fromkeys(sid for ng in nodegroups for sid in ng.subnet_ids))
        subnets = _describe_subnets(ec2, subnet_ids)

        role_arns = list(dict.fromkeys(extra_role_arns or []))
        iam_roles = _lookup_iam_roles(iam, role_arns)

        return AwsSnapshot(
            cluster=cluster,
            nodegroups=nodegroups,
            subnets=subnets,
            iam_roles=iam_roles,
            version_support=_collect_version_support(eks, cluster.version),
            addons=_collect_addons(eks, cluster_name, cluster.version),
            collected_at=dt.datetime.now(dt.UTC),
        )
    except (BotoCoreError, ClientError) as exc:
        logger.warning("aws_snapshot_failed", error=str(exc))
        return None
    except Exception:
        logger.warning("aws_snapshot_failed_unexpected", exc_info=True)
        return None
