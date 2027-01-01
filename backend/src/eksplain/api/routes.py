"""All `/api/*` endpoints except `/api/events` (see `api/sse.py`).

Mount order note: this router — and FastAPI's own
`/docs`/`/openapi.json` — must be included *before* any future static-SPA catch-all
mount. `main.py` mounts the built frontend's static files after this router so a
`/`-level catch-all never shadows `/api/*`, `/docs`, or `/openapi.json`.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException, Query, Response, status
from pydantic import BaseModel

from eksplain.checks.registry import CHECKS
from eksplain.config import settings
from eksplain.models import Category, Finding, Severity
from eksplain.runner import store

router = APIRouter(prefix="/api")

# score = max(0, min(100, 100 - 25*critical - 10*high - 3*medium - 1*low)).
# `info` findings don't deduct.
_SEVERITY_WEIGHTS: dict[Severity, int] = {
    Severity.CRITICAL: 25,
    Severity.HIGH: 10,
    Severity.MEDIUM: 3,
    Severity.LOW: 1,
    Severity.INFO: 0,
}


def _health_score(findings: list[Finding]) -> int:
    deduction = sum(_SEVERITY_WEIGHTS[f.severity] for f in findings)
    return max(0, min(100, 100 - deduction))


class HealthResponse(BaseModel):
    status: str
    version: str
    last_scan_at: datetime | None
    k8s_reachable: bool
    aws_reachable: bool


class ClusterSummaryResponse(BaseModel):
    node_count: int
    pod_count: int
    k8s_version: str | None
    eks_cluster_name: str | None
    eks_cluster_version: str | None
    health_score: int | None
    cluster_readable: bool | None
    cluster_error: str | None
    last_scan_at: datetime | None


class FindingsListResponse(BaseModel):
    items: list[Finding]
    total: int


class ScanTriggerResponse(BaseModel):
    scan_id: str
    started_at: datetime


class ScanStatusResponse(BaseModel):
    state: str
    scan_id: str | None
    started_at: datetime | None
    finished_at: datetime | None
    duration_s: float | None
    findings_count: int
    error: str | None


class CheckMeta(BaseModel):
    id: str
    title: str
    category: Category
    description: str


@router.get("/health", response_model=HealthResponse)
async def get_health(response: Response) -> HealthResponse:
    # fail readiness/liveness (503) once k8s has been unreachable for
    # `settings.k8s_unreachable_threshold` consecutive scan attempts, instead of
    # always returning 200 regardless of the body's k8s_reachable/aws_reachable
    # flags (which the Helm chart's plain httpGet probes never inspect). A single
    # transient failure doesn't trip this -- avoids flapping the Deployment on a
    # one-off scan hiccup. AWS being unreachable stays a 200 (partial-degrade, not
    # a liveness failure) -- an AWS/moto outage must not restart-loop
    # a pod that's still correctly serving k8s-only diagnostics.
    k8s_unreachable = store.k8s_consecutive_failures >= settings.k8s_unreachable_threshold
    if k8s_unreachable:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(
        status="unreachable" if k8s_unreachable else "ok",
        version=settings.version,
        last_scan_at=store.status.finished_at,
        k8s_reachable=store.k8s_reachable,
        aws_reachable=store.aws_reachable,
    )


@router.get("/cluster", response_model=ClusterSummaryResponse)
async def get_cluster() -> ClusterSummaryResponse:
    cluster = store.last_cluster_snapshot
    aws = store.last_aws_snapshot
    return ClusterSummaryResponse(
        node_count=len(cluster.nodes) if cluster else 0,
        pod_count=len(cluster.pods) if cluster else 0,
        k8s_version=cluster.k8s_version if cluster else None,
        eks_cluster_name=aws.cluster.name if aws and aws.cluster else None,
        eks_cluster_version=aws.cluster.version if aws and aws.cluster else None,
        # No score unless the cluster was read: zero findings would read as 100.
        health_score=_health_score(store.findings) if store.cluster_readable else None,
        cluster_readable=store.cluster_readable,
        cluster_error=store.cluster_error,
        last_scan_at=store.status.finished_at,
    )


@router.get("/findings", response_model=FindingsListResponse)
async def list_findings(
    severity: Severity | None = Query(default=None),
    category: Category | None = Query(default=None),
    namespace: str | None = Query(default=None),
    check_id: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> FindingsListResponse:
    items = store.findings
    if severity is not None:
        items = [f for f in items if f.severity == severity]
    if category is not None:
        items = [f for f in items if f.category == category]
    if namespace is not None:
        items = [f for f in items if f.resource.namespace == namespace]
    if check_id is not None:
        items = [f for f in items if f.check_id == check_id]
    total = len(items)
    page = items[offset : offset + limit]
    return FindingsListResponse(items=page, total=total)


@router.get("/findings/{finding_id}", response_model=Finding)
async def get_finding(finding_id: str) -> Finding:
    finding = store.get_finding(finding_id)
    if finding is None:
        raise HTTPException(status_code=404, detail="finding not found")
    return finding


@router.post("/scan", response_model=ScanTriggerResponse, status_code=status.HTTP_202_ACCEPTED)
async def post_scan(response: Response) -> ScanTriggerResponse:
    response.status_code = status.HTTP_202_ACCEPTED
    scan_status = await store.trigger_scan()
    assert scan_status.scan_id is not None
    assert scan_status.started_at is not None
    return ScanTriggerResponse(scan_id=scan_status.scan_id, started_at=scan_status.started_at)


@router.get("/scan/status", response_model=ScanStatusResponse)
async def get_scan_status() -> ScanStatusResponse:
    s = store.status
    return ScanStatusResponse(
        state=s.state.value,
        scan_id=s.scan_id,
        started_at=s.started_at,
        finished_at=s.finished_at,
        duration_s=s.duration_s,
        findings_count=s.findings_count,
        error=s.error,
    )


@router.get("/checks", response_model=list[CheckMeta])
async def list_checks() -> list[CheckMeta]:
    return [
        CheckMeta(id=check.id, title=check.title, category=check.category, description=check.title)
        for check in CHECKS
    ]
