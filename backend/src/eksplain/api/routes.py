"""All `/api/*` endpoints except `/api/events` (see `api/sse.py`).

Mount order note: this router — and FastAPI's own
`/docs`/`/openapi.json` — must be included *before* any future static-SPA catch-all
mount. `main.py` mounts the built frontend's static files after this router so a
`/`-level catch-all never shadows `/api/*`, `/docs`, or `/openapi.json`.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from enum import StrEnum

from fastapi import APIRouter, HTTPException, Query, Response, status
from pydantic import BaseModel, Field

from eksplain.alerts import AlertStatus
from eksplain.config import settings
from eksplain.history import HistoryPoint, Record
from eksplain.models import (
    SEVERITY_ORDER,
    Category,
    Finding,
    FindingView,
    Mute,
    MuteScope,
    Severity,
    health_score,
)
from eksplain.report import MEDIA_TYPES, Report, ReportFormat, render
from eksplain.runner import store
from eksplain.views import current_views, view

router = APIRouter(prefix="/api")


class HealthResponse(BaseModel):
    status: str
    version: str
    last_scan_at: datetime | None
    k8s_reachable: bool
    aws_reachable: bool
    history_persistent: bool


class ClusterSummaryResponse(BaseModel):
    node_count: int
    pod_count: int
    k8s_version: str | None
    eks_cluster_name: str | None
    eks_cluster_version: str | None
    health_score: int | None
    muted_count: int
    cluster_readable: bool | None
    cluster_error: str | None
    last_scan_at: datetime | None


class FindingsListResponse(BaseModel):
    items: list[FindingView]
    total: int


class MutedFilter(StrEnum):
    HIDE = "false"
    ONLY = "true"
    ALL = "all"


class FindingsSort(StrEnum):
    SEVERITY = "severity"
    FIRST_SEEN = "first_seen"


class MuteRequest(BaseModel):
    scope: MuteScope = MuteScope.FINDING
    reason: str | None = Field(default=None, max_length=500)
    hours: float | None = Field(default=None, gt=0, le=24 * 365)


class MuteResponse(Mute):
    matching: int


class ChangesResponse(BaseModel):
    since: datetime | None
    until: datetime | None
    new: list[FindingView]
    resolved: list[FindingView]


class HistoryResponse(BaseModel):
    points: list[HistoryPoint]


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
        history_persistent=store.history.persistent,
    )


def _split_muted() -> tuple[list[FindingView], list[FindingView]]:
    """The latest findings as (open, muted)."""
    views = current_views(store.history, store.findings)
    return [v for v in views if v.mute is None], [v for v in views if v.mute is not None]


def _score(findings: list[FindingView]) -> int | None:
    # No score unless the cluster was read: zero findings would read as 100.
    return health_score(list[Finding](findings)) if store.cluster_readable else None


@router.get("/cluster", response_model=ClusterSummaryResponse)
async def get_cluster() -> ClusterSummaryResponse:
    cluster = store.last_cluster_snapshot
    aws = store.last_aws_snapshot
    active, muted = _split_muted()
    return ClusterSummaryResponse(
        node_count=len(cluster.nodes) if cluster else 0,
        pod_count=len(cluster.pods) if cluster else 0,
        k8s_version=cluster.k8s_version if cluster else None,
        eks_cluster_name=aws.cluster.name if aws and aws.cluster else None,
        eks_cluster_version=aws.cluster.version if aws and aws.cluster else None,
        health_score=_score(active),
        muted_count=len(muted),
        cluster_readable=store.cluster_readable,
        cluster_error=store.cluster_error,
        last_scan_at=store.status.finished_at,
    )


def _mentions(finding: FindingView, text: str) -> bool:
    resource = finding.resource
    fields = (
        finding.title,
        finding.check_id,
        finding.probable_cause,
        resource.kind,
        resource.namespace or "",
        resource.name,
    )
    return any(text in value.casefold() for value in fields)


@router.get("/findings", response_model=FindingsListResponse)
async def list_findings(
    severity: Severity | None = Query(default=None),
    category: Category | None = Query(default=None),
    namespace: str | None = Query(default=None),
    check_id: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=200),
    muted: MutedFilter = Query(default=MutedFilter.HIDE),
    sort: FindingsSort = Query(default=FindingsSort.SEVERITY),
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> FindingsListResponse:
    items = current_views(store.history, store.findings)
    if muted != MutedFilter.ALL:
        items = [f for f in items if (f.mute is not None) == (muted == MutedFilter.ONLY)]
    if severity is not None:
        items = [f for f in items if f.severity == severity]
    if category is not None:
        items = [f for f in items if f.category == category]
    if namespace is not None:
        items = [f for f in items if f.resource.namespace == namespace]
    if check_id is not None:
        items = [f for f in items if f.check_id == check_id]
    if q:
        items = [f for f in items if _mentions(f, q.casefold())]
    if sort == FindingsSort.FIRST_SEEN:
        items = sorted(items, key=lambda f: f.first_seen, reverse=True)
    total = len(items)
    page = items[offset : offset + limit]
    return FindingsListResponse(items=page, total=total)


def _find(finding_id: str) -> FindingView:
    """A finding from the latest scan, or else from history."""
    current = store.get_finding(finding_id)
    record = store.history.records([finding_id]).get(finding_id)
    mutes = store.history.mutes()
    if current is not None:
        if record is not None and record.resolved_at is not None:
            record = None
        return view(current, record, mutes)
    if record is not None:
        return view(record.finding, record, mutes)
    raise HTTPException(status_code=404, detail="finding not found")


@router.get("/findings/{finding_id}", response_model=FindingView)
async def get_finding(finding_id: str) -> FindingView:
    return _find(finding_id)


def _mute_response(mute: Mute) -> MuteResponse:
    return MuteResponse(**dict(mute), matching=sum(mute.matches(f) for f in store.findings))


@router.post(
    "/findings/{finding_id}/mute",
    response_model=MuteResponse,
    status_code=status.HTTP_201_CREATED,
)
async def mute_finding(finding_id: str, request: MuteRequest) -> MuteResponse:
    mute = store.history.add_mute(_find(finding_id), request.scope, request.reason, request.hours)
    await store.publish_findings_changed()
    return _mute_response(mute)


@router.get("/mutes", response_model=list[MuteResponse])
async def list_mutes() -> list[MuteResponse]:
    return [_mute_response(mute) for mute in store.history.mutes()]


@router.delete("/mutes/{mute_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_mute(mute_id: str) -> None:
    if not store.history.remove_mute(mute_id):
        raise HTTPException(status_code=404, detail="mute not found")
    await store.publish_findings_changed()


@router.get("/changes", response_model=ChangesResponse)
async def get_changes(
    since: datetime | None = Query(default=None),
    hours: float | None = Query(default=None, gt=0, le=24 * 365),
) -> ChangesResponse:
    """What appeared and what was resolved: since the previous scan by default."""
    if since is None and hours is not None:
        since = datetime.now(UTC) - timedelta(hours=hours)
    if since is None:
        since = store.history.previous_scan_at()
    elif since.tzinfo is None:
        since = since.replace(tzinfo=UTC)
    if since is None:
        return ChangesResponse(since=None, until=store.status.finished_at, new=[], resolved=[])
    new, resolved = store.history.changes(since)
    mutes = store.history.mutes()

    def _views(records: list[Record]) -> list[FindingView]:
        views = [view(r.finding, r, mutes) for r in records]
        return sorted(
            (v for v in views if v.mute is None), key=lambda v: SEVERITY_ORDER.index(v.severity)
        )

    return ChangesResponse(
        since=since, until=store.status.finished_at, new=_views(new), resolved=_views(resolved)
    )


@router.get("/history", response_model=HistoryResponse)
async def get_history(hours: float = Query(default=24, gt=0, le=24 * 365)) -> HistoryResponse:
    since = datetime.now(UTC) - timedelta(hours=hours)
    return HistoryResponse(points=store.history.points(since))


@router.get("/export")
async def export_report(
    fmt: ReportFormat = Query(default=ReportFormat.HTML, alias="format"),
) -> Response:
    cluster = store.last_cluster_snapshot
    aws = store.last_aws_snapshot
    active, muted = _split_muted()
    now = datetime.now(UTC)
    report = Report(
        generated_at=now,
        last_scan_at=store.status.finished_at,
        cluster_readable=store.cluster_readable,
        cluster_error=store.cluster_error,
        eks_cluster_name=aws.cluster.name if aws and aws.cluster else None,
        k8s_version=cluster.k8s_version if cluster else None,
        health_score=_score(active),
        findings=active,
        muted=muted,
    )
    filename = f"eksplain-report-{now:%Y%m%d-%H%M}.{fmt.value}"
    return Response(
        content=render(report, fmt),
        media_type=MEDIA_TYPES[fmt],
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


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


class AlertTestRequest(BaseModel):
    """Empty, but required: a body in JSON keeps other websites from sending it."""


@router.get("/alerts", response_model=AlertStatus)
async def get_alerts() -> AlertStatus:
    return store.alerter.status()


@router.post("/alerts/test", response_model=AlertStatus)
async def test_alert(request: AlertTestRequest) -> AlertStatus:
    """Send a test message to the webhook. `last_error` says why it did not arrive."""
    if not settings.alert_webhook_url:
        raise HTTPException(status_code=409, detail="EKSPLAIN_ALERT_WEBHOOK_URL is not set")
    await store.alerter.send({"text": "Test message from Eksplain: alerts work.", "findings": []})
    return store.alerter.status()
