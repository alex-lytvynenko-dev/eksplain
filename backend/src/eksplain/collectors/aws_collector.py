"""Talks to AWS (boto3 `eks`/`ec2`/`iam` clients) and builds an `AwsSnapshot`.

Mock and real AWS differ by configuration only: with `EKSPLAIN_AWS_ENDPOINT_URL`
set, every client goes to that one URL (a moto server); with it unset and
`EKSPLAIN_AWS_ENABLED=true`, boto3 uses each service's default AWS endpoint and its
normal credential chain (IRSA, instance profile, env vars). The cluster described is
`EKSPLAIN_EKS_CLUSTER_NAME` (default "demo", the cluster the moto lab seeds).

The pod-level checks (pod.crashloop/pod.oomkilled/pod.pending.resources) are purely
k8s-side and don't use this collector at all. This is deliberately a thin "does it
connect" implementation — `describe_cluster` + nodegroups + subnets — wired so Phase
3's EKS checks (eks.version, eks.cni.ip_exhaustion, eks.auth, eks.irsa,
eks.nodegroup, ...) can extend it rather than design the AWS session/error-handling
from scratch.

If the AWS endpoint is unreachable, misconfigured, or any call raises, the whole
snapshot collection returns None (logged as a warning) — the runner treats `None` as
"AWS unreachable" and still completes the k8s-only checks.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

import boto3
import structlog
from botocore.exceptions import BotoCoreError, ClientError

from eksplain.collectors.aws_snapshot import (
    AwsSnapshot,
    EksClusterInfo,
    IamRoleInfo,
    NodegroupInfo,
    SubnetInfo,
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
            collected_at=dt.datetime.now(dt.UTC),
        )
    except (BotoCoreError, ClientError) as exc:
        logger.warning("aws_snapshot_failed", error=str(exc))
        return None
    except Exception:
        logger.warning("aws_snapshot_failed_unexpected", exc_info=True)
        return None
