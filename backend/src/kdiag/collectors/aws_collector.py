"""Talks to AWS (boto3 `eks`/`ec2` clients, via moto's `endpoint_url` now, real AWS
later by configuration only — project constraint) and builds an `AwsSnapshot`.

Phase 2's three checks (pod.crashloop/pod.oomkilled/pod.pending.resources) are purely
k8s-side and don't use this collector at all. This is deliberately a thin "does it
connect" implementation — `describe_cluster` + nodegroups + subnets — wired so Phase
3's EKS checks (eks.version, eks.cni.ip_exhaustion, eks.auth, eks.irsa,
eks.nodegroup, ...) can extend it rather than design the AWS session/error-handling
from scratch.

If the AWS endpoint is unreachable, misconfigured, or any call raises, the whole
snapshot collection returns None (logged as a warning) — the runner treats `None` as
"AWS unreachable" and still completes the k8s-only checks (PLAN.md §3).
"""

from __future__ import annotations

import datetime as dt
from typing import Any

import boto3
import structlog
from botocore.exceptions import BotoCoreError, ClientError

from kdiag.collectors.aws_snapshot import (
    AwsSnapshot,
    EksClusterInfo,
    IamRoleInfo,
    NodegroupInfo,
    SubnetInfo,
)
from kdiag.config import settings

logger = structlog.get_logger(__name__)

EKS_CLUSTER_NAME = "demo"
"""The mock environment (deploy/moto_seed.py) seeds exactly one EKS cluster, "demo".
A future real-AWS deployment would make this configurable; kept as a constant here
since nothing in SPEC requires multi-cluster support in Phase 2/3."""


def _session() -> boto3.session.Session:
    # Credentials come from the environment (AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY),
    # exactly as boto3 would pick them up against real AWS later — no hardcoded creds.
    return boto3.session.Session(region_name=settings.aws_region)


def _describe_cluster(eks: Any) -> EksClusterInfo | None:
    resp = eks.describe_cluster(name=EKS_CLUSTER_NAME)
    cluster = resp["cluster"]
    return EksClusterInfo(
        name=cluster["name"],
        version=cluster["version"],
        status=cluster["status"],
        arn=cluster["arn"],
        tags=cluster.get("tags", {}),
    )


def _describe_nodegroups(eks: Any) -> list[NodegroupInfo]:
    names = eks.list_nodegroups(clusterName=EKS_CLUSTER_NAME).get("nodegroups", [])
    nodegroups: list[NodegroupInfo] = []
    for name in names:
        ng = eks.describe_nodegroup(clusterName=EKS_CLUSTER_NAME, nodegroupName=name)["nodegroup"]
        nodegroups.append(
            NodegroupInfo(
                name=ng["nodegroupName"],
                status=ng["status"],
                role_arn=ng.get("nodeRole"),
                subnet_ids=ng.get("subnets", []),
            )
        )
    return nodegroups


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
    """`arn:aws:iam::123456789012:role/kdiag-demo-good-role` -> `kdiag-demo-good-role`.
    IAM role ARNs always end in `role/<name>` (optionally with a path prefix before
    the name, e.g. `role/path/to/name` — only the trailing segment is the role name
    IAM's `get_role` API actually takes)."""
    return arn.rsplit("/", 1)[-1]


def _lookup_iam_roles(iam: Any, arns: list[str]) -> dict[str, IamRoleInfo]:
    """Per-ARN `iam.get_role` existence lookup (not a bulk list — Phase 3's
    `eks.irsa`/`eks.auth` checks need to know about specific ARNs referenced by k8s
    objects, which the AWS side can't enumerate on its own). Any error — a real
    `NoSuchEntity` ClientError, any other AWS error, or an unexpected exception — is
    treated as "role not found" rather than raised, per the project's soft-degrade
    convention (DECISIONS D9): a lookup failure must never abort the whole AWS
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
    if not settings.aws_endpoint_url:
        logger.info("aws_collector_skipped", reason="no_endpoint_configured")
        return None

    session = _session()
    try:
        eks = session.client("eks", endpoint_url=settings.aws_endpoint_url)
        ec2 = session.client("ec2", endpoint_url=settings.aws_endpoint_url)
        iam = session.client("iam", endpoint_url=settings.aws_endpoint_url)

        cluster = _describe_cluster(eks)
        if cluster is None:
            return None
        nodegroups = _describe_nodegroups(eks)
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
            collected_at=dt.datetime.now(dt.UTC),
        )
    except (BotoCoreError, ClientError) as exc:
        logger.warning("aws_snapshot_failed", error=str(exc))
        return None
    except Exception:
        logger.warning("aws_snapshot_failed_unexpected", exc_info=True)
        return None
