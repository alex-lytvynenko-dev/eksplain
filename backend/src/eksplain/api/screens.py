"""Endpoints shaped for dashboard screens: the cluster map and the checks page.

Both are derived from the latest scan, like everything in `routes.py`.
"""

from __future__ import annotations

import re
from enum import StrEnum

from fastapi import APIRouter
from pydantic import BaseModel

from eksplain.checks.registry import CHECKS
from eksplain.collectors.k8s_snapshot import PodInfo
from eksplain.config import settings
from eksplain.models import Category
from eksplain.runner import store

router = APIRouter(prefix="/api")

# What a check cannot see when AWS was not read. Every other check, including
# eks.ebs_csi and eks.lb_controller, needs only the Kubernetes API.
NEEDS_AWS = {"eks.version", "eks.auth", "eks.irsa", "eks.nodegroup"}
PARTLY_NEEDS_AWS = {"eks.cni.ip_exhaustion"}

_PRESSURES = ("MemoryPressure", "DiskPressure", "PIDPressure")
_FINISHED_PHASES = {"Succeeded", "Failed"}


class MapPod(BaseModel):
    name: str
    namespace: str
    workload: str
    """The Deployment, StatefulSet, DaemonSet or CronJob the pod belongs to, else its own name."""
    workload_kind: str
    phase: str


class MapNode(BaseModel):
    name: str
    ready: bool
    pressures: list[str]
    pods: list[MapPod]


class ClusterMapResponse(BaseModel):
    nodes: list[MapNode]
    waiting: list[MapPod]
    """Pods that have no node yet."""


class CheckResult(StrEnum):
    PASSED = "passed"
    PROBLEMS = "problems"
    SKIPPED = "skipped"
    PARTIAL = "partial"
    FAILED = "failed"
    NOT_RUN = "not_run"


class CheckReason(StrEnum):
    """Why a check did not fully run."""

    CLUSTER_UNREADABLE = "cluster_unreadable"
    AWS_UNREACHABLE = "aws_unreachable"
    AWS_OFF = "aws_off"
    ERROR = "error"


class CheckMeta(BaseModel):
    id: str
    title: str
    category: Category
    description: str
    result: CheckResult
    reason: CheckReason | None
    findings_count: int


def workload_of(pod: PodInfo) -> tuple[str, str]:
    """Kind and name of the workload a pod belongs to. Kubernetes links a pod only to its
    direct owner: a Deployment's ReplicaSet is named `<deployment>-<hash>` and a CronJob's
    Job `<cronjob>-<minutes>`, so strip that suffix."""
    if not pod.owner_name or not pod.owner_kind:
        return "Pod", pod.name
    if pod.owner_kind == "ReplicaSet":
        name = re.sub(r"-[a-z0-9]{5,10}$", "", pod.owner_name)
        return ("Deployment", name) if name != pod.owner_name else ("ReplicaSet", name)
    if pod.owner_kind == "Job":
        name = re.sub(r"-\d{8,10}$", "", pod.owner_name)
        return ("CronJob", name) if name != pod.owner_name else ("Job", name)
    return pod.owner_kind, pod.owner_name


@router.get("/map", response_model=ClusterMapResponse)
async def get_map() -> ClusterMapResponse:
    cluster = store.last_cluster_snapshot
    if cluster is None or not store.cluster_readable:
        return ClusterMapResponse(nodes=[], waiting=[])

    pods_by_node: dict[str | None, list[MapPod]] = {}
    for pod in sorted(cluster.pods, key=lambda p: (p.namespace, p.name)):
        if pod.phase in _FINISHED_PHASES:
            continue
        kind, workload = workload_of(pod)
        pods_by_node.setdefault(pod.node_name, []).append(
            MapPod(
                name=pod.name,
                namespace=pod.namespace,
                workload=workload,
                workload_kind=kind,
                phase=pod.phase,
            )
        )
    return ClusterMapResponse(
        nodes=[
            MapNode(
                name=node.name,
                ready=node.conditions.get("Ready") == "True",
                pressures=[p for p in _PRESSURES if node.conditions.get(p) == "True"],
                pods=pods_by_node.get(node.name, []),
            )
            for node in cluster.nodes
        ],
        waiting=pods_by_node.get(None, []),
    )


def _result(check_id: str, findings_count: int) -> tuple[CheckResult, CheckReason | None]:
    if store.cluster_readable is None:
        return CheckResult.NOT_RUN, None
    if not store.cluster_readable:
        return CheckResult.SKIPPED, CheckReason.CLUSTER_UNREADABLE
    if check_id in store.failed_checks:
        return CheckResult.FAILED, CheckReason.ERROR

    no_aws = None
    if not settings.aws_collection_enabled:
        no_aws = CheckReason.AWS_OFF
    elif not store.aws_reachable:
        no_aws = CheckReason.AWS_UNREACHABLE
    if no_aws and check_id in NEEDS_AWS:
        return CheckResult.SKIPPED, no_aws
    if findings_count:
        return CheckResult.PROBLEMS, None
    if no_aws and check_id in PARTLY_NEEDS_AWS:
        return CheckResult.PARTIAL, no_aws
    return CheckResult.PASSED, None


@router.get("/checks", response_model=list[CheckMeta])
async def list_checks() -> list[CheckMeta]:
    counts: dict[str, int] = {}
    for finding in store.findings:
        counts[finding.check_id] = counts.get(finding.check_id, 0) + 1
    checks = []
    for check in CHECKS:
        count = counts.get(check.id, 0)
        result, reason = _result(check.id, count)
        checks.append(
            CheckMeta(
                id=check.id,
                title=check.title,
                category=check.category,
                description=check.title,
                result=result,
                reason=reason,
                findings_count=count,
            )
        )
    return checks
