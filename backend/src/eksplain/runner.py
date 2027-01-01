"""In-memory scan store, scan runner, background scan loop, and the SSE fan-out
primitive consumed by `api/sse.py`.

Scheduling: a plain `asyncio.create_task` loop on a configurable interval
(`EKSPLAIN_SCAN_INTERVAL_SECONDS`, default 60s) guarded by an `asyncio.Lock` so the
periodic loop and a `POST /api/scan` request can never run overlapping scans.

`ScanStore.trigger_scan()` starts a scan (or, if one is already running, returns its
status) and returns immediately — it does not await the collectors/checks, so
`POST /api/scan` can respond with `202 {scan_id, started_at}` right away.
`ScanStore.run_scan()` triggers *and* awaits completion; used by the background loop
and by tests that need a deterministic finished state.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

import structlog
from starlette.concurrency import run_in_threadpool

from eksplain.alerts import Alerter
from eksplain.checks.base import Snapshot
from eksplain.checks.registry import CHECKS
from eksplain.collectors.aws_collector import collect_aws_snapshot
from eksplain.collectors.aws_snapshot import AwsSnapshot
from eksplain.collectors.k8s_collector import collect_cluster_snapshot
from eksplain.collectors.k8s_snapshot import IRSA_ROLE_ARN_ANNOTATION, ClusterSnapshot
from eksplain.config import settings
from eksplain.history import History
from eksplain.models import Category, Finding, ResourceRef, Severity
from eksplain.problems import assign_problems

logger = structlog.get_logger(__name__)

AWS_UNREACHABLE_CHECK_ID = "eks.aws_unreachable"
AWS_UNREACHABLE_DOCS_LINK = "docs/checks.md#eksaws_unreachable"


def _build_aws_unreachable_finding() -> Finding:
    """an info-severity Finding emitted (instead of
    silently emitting zero EKS findings, which is indistinguishable from "no EKS
    issues") when AWS collection was actually attempted this scan
    (`settings.aws_collection_enabled`) but failed. Deliberately NOT emitted when AWS
    collection is turned off -- that's a deliberate k8s-only
    deployment choice, not a failure, and would spam a finding on every single scan
    forever otherwise."""
    resource = ResourceRef(kind="AwsSnapshot", name="aws")
    return Finding(
        id=Finding.make_id(AWS_UNREACHABLE_CHECK_ID, resource),
        check_id=AWS_UNREACHABLE_CHECK_ID,
        title="AWS/EKS data unreachable this scan",
        severity=Severity.INFO,
        category=Category.EKS_CONTROL_PLANE,
        resource=resource,
        evidence={
            "aws_endpoint_url": settings.aws_endpoint,
            "eks_cluster_name": settings.eks_cluster_name,
            "aws_region": settings.aws_region,
        },
        probable_cause=(
            "AWS collection is enabled, but this scan's AWS/EKS collection "
            "attempt failed (endpoint unreachable, or a boto3 call errored -- see the "
            "'aws_snapshot_failed'/'aws_snapshot_failed_unexpected' warning log for the "
            "underlying exception). All eks.* checks were skipped this scan; k8s-only "
            "checks still ran normally."
        ),
        remediation=(
            "Confirm the AWS (or moto) endpoint is reachable from inside the cluster, "
            "that credentials and region are valid, and that EKSPLAIN_EKS_CLUSTER_NAME "
            "names an existing cluster. This finding clears automatically "
            "on the next scan once AWS collection succeeds again."
        ),
        docs_link=AWS_UNREACHABLE_DOCS_LINK,
        timestamp=datetime.now(UTC),
    )


def unreadable_checks(cluster: ClusterSnapshot) -> set[str]:
    return {
        check.id
        for check in CHECKS
        if (needs := getattr(check, "needs", None)) and getattr(cluster, needs) is None
    }


class ScanState(StrEnum):
    IDLE = "idle"
    RUNNING = "running"


@dataclass
class ScanStatus:
    state: ScanState = ScanState.IDLE
    scan_id: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    duration_s: float | None = None
    findings_count: int = 0
    error: str | None = None


class ScanStore:
    """Holds the latest scan's findings, status, and the raw snapshots needed by
    `GET /api/cluster`. One scan's results fully replace the previous one here;
    `history` keeps what came before."""

    def __init__(self, history: History | None = None) -> None:
        self._history = history
        self.alerter = Alerter()
        self.findings: list[Finding] = []
        self.status: ScanStatus = ScanStatus()
        self.k8s_reachable: bool = False
        self.aws_reachable: bool = False
        self.cluster_readable: bool | None = None
        """Whether the last *finished* scan could read the cluster (None before the
        first one). Set together with `findings`, so a scan in progress never pairs
        one scan's answer with another's findings."""
        self.cluster_error: str | None = None
        self.failed_checks: set[str] = set()
        """Ids of the checks that raised in the last finished scan."""
        self.forbidden_checks: set[str] = set()
        """Ids of the checks whose objects eksplain was not allowed to list."""
        self.k8s_consecutive_failures: int = 0
        """consecutive failed k8s collection attempts, reset to 0 on
        any success. `GET /api/health` returns 503 once this reaches
        `settings.k8s_unreachable_threshold`, so a single transient scan failure
        doesn't flap the Deployment's readiness/liveness probes."""
        self.last_cluster_snapshot: ClusterSnapshot | None = None
        self.last_aws_snapshot: AwsSnapshot | None = None
        self._lock = asyncio.Lock()
        self._scan_task: asyncio.Task[None] | None = None
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()

    @property
    def history(self) -> History:
        """Opened on first use, so that importing this module creates no files."""
        if self._history is None:
            self._history = History(settings.db_path, settings.history_retention_days)
        return self._history

    async def publish_findings_changed(self) -> None:
        await self._publish("finding_update", {"findings_count": len(self.findings)})

    def get_finding(self, finding_id: str) -> Finding | None:
        for finding in self.findings:
            if finding.id == finding_id:
                return finding
        return None

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(queue)

    async def _publish(self, event: str, data: dict[str, Any]) -> None:
        for queue in list(self._subscribers):
            await queue.put({"event": event, "data": json.dumps(data)})

    async def trigger_scan(self) -> ScanStatus:
        """Start a scan if none is running, else return the in-flight scan's status.
        Returns as soon as the scan is marked RUNNING — does not wait for
        collectors/checks to finish (so HTTP callers get a fast 202)."""
        async with self._lock:
            if self.status.state == ScanState.RUNNING:
                return self.status
            scan_id = str(uuid.uuid4())
            started_at = datetime.now(UTC)
            self.status = ScanStatus(
                state=ScanState.RUNNING, scan_id=scan_id, started_at=started_at
            )
            self._scan_task = asyncio.create_task(self._execute(scan_id, started_at))
        await self._publish(
            "scan_started", {"scan_id": scan_id, "started_at": started_at.isoformat()}
        )
        return self.status

    async def run_scan(self) -> ScanStatus:
        """Trigger a scan and wait for it to actually finish. Used by the background
        loop (so iterations don't pile up) and by tests that need a deterministic
        finished state."""
        await self.trigger_scan()
        if self._scan_task is not None:
            await self._scan_task
        return self.status

    async def _execute(self, scan_id: str, started_at: datetime) -> None:
        cluster_snapshot: ClusterSnapshot | None = None
        aws_snapshot: AwsSnapshot | None = None
        error: str | None = None

        try:
            cluster_snapshot = await run_in_threadpool(collect_cluster_snapshot)
            self.k8s_reachable = True
            self.k8s_consecutive_failures = 0
            self.last_cluster_snapshot = cluster_snapshot
        except Exception as exc:
            self.k8s_reachable = False
            self.k8s_consecutive_failures += 1
            error = f"k8s collection failed: {exc}"
            logger.error("k8s_collection_failed", exc_info=True)

        # eks.irsa needs AWS IAM existence lookups for ServiceAccount role-arn
        # annotations, but the AWS collector has no visibility into k8s objects on
        # its own (collectors are independent) — extract the ARNs to look up from
        # the just-collected ClusterSnapshot and pass them through explicitly.
        irsa_role_arns: list[str] = []
        if cluster_snapshot is not None:
            irsa_role_arns = [
                arn
                for sa in cluster_snapshot.service_accounts
                if (arn := sa.annotations.get(IRSA_ROLE_ARN_ANNOTATION)) is not None
            ]

        try:
            aws_snapshot = await run_in_threadpool(collect_aws_snapshot, irsa_role_arns)
            self.aws_reachable = aws_snapshot is not None
            self.last_aws_snapshot = aws_snapshot
        except Exception:
            self.aws_reachable = False
            logger.warning("aws_collection_failed", exc_info=True)

        findings: list[Finding] = []
        failed_checks: set[str] = set()
        forbidden_checks = unreadable_checks(cluster_snapshot) if cluster_snapshot else set()

        # AWS was configured (an attempt was expected) but this scan's
        # collection came back empty -- surface that as an info finding rather than
        # silently emitting zero EKS findings (indistinguishable from "no EKS issues").
        # Never fires when AWS collection is turned off
        # (settings.aws_collection_enabled false) -- that's a deliberate k8s-only
        # deployment, not a failure.
        if settings.aws_collection_enabled and aws_snapshot is None:
            findings.append(_build_aws_unreachable_finding())

        if cluster_snapshot is not None:
            snapshot = Snapshot(cluster=cluster_snapshot, aws=aws_snapshot)

            def _run_checks() -> list[Finding]:
                # checks are pure/non-I/O, but still synchronous
                # CPU-bound work -- run them off the event loop thread (matching the
                # pattern already used for the two collector calls above) so a slow
                # check degrades scan latency without stalling concurrent SSE/HTTP
                # requests being served on the loop.
                results: list[Finding] = []
                for check in CHECKS:
                    try:
                        results.extend(check.run(snapshot))
                    except Exception:
                        # One bad check must not abort the whole scan or drop the
                        # other checks' findings for this pass.
                        failed_checks.add(getattr(check, "id", "?"))
                        logger.error(
                            "check_failed", check_id=getattr(check, "id", "?"), exc_info=True
                        )
                return results

            findings.extend(await run_in_threadpool(_run_checks))
            assign_problems(findings, cluster_snapshot)

        # Only a scan that read the cluster says anything about what is resolved.
        if cluster_snapshot is not None:
            aws_missing = settings.aws_collection_enabled and aws_snapshot is None

            def _unevaluated(check_id: str) -> bool:
                return check_id in failed_checks | forbidden_checks or (
                    aws_missing
                    and check_id.startswith("eks.")
                    and check_id != AWS_UNREACHABLE_CHECK_ID
                )

            try:
                await run_in_threadpool(
                    self.history.record_scan,
                    datetime.now(UTC),
                    findings,
                    _unevaluated,
                    aws_missing,
                    len(failed_checks),
                )
                self.alerter.notify(
                    self.history,
                    findings,
                    settings.eks_cluster_name if settings.aws_collection_enabled else None,
                )
            except Exception:
                # A full disk must not hide the findings themselves.
                logger.error("history_record_failed", exc_info=True)

        self.findings = findings
        self.failed_checks = failed_checks
        self.forbidden_checks = forbidden_checks
        self.cluster_readable = cluster_snapshot is not None
        self.cluster_error = error
        finished_at = datetime.now(UTC)
        duration_s = (finished_at - started_at).total_seconds()
        self.status = ScanStatus(
            state=ScanState.IDLE,
            scan_id=scan_id,
            started_at=started_at,
            finished_at=finished_at,
            duration_s=duration_s,
            findings_count=len(findings),
            error=error,
        )
        await self._publish(
            "scan_finished",
            {
                "scan_id": scan_id,
                "finished_at": finished_at.isoformat(),
                "duration_s": duration_s,
                "findings_count": len(findings),
            },
        )
        await self.publish_findings_changed()


store = ScanStore()


async def scan_loop() -> None:
    """Background task: runs a scan, sleeps `EKSPLAIN_SCAN_INTERVAL_SECONDS`, repeats.
    Started from `main.py`'s lifespan and cancelled on shutdown."""
    while True:
        try:
            await store.run_scan()
        except Exception:
            logger.error("scan_loop_iteration_failed", exc_info=True)
        await asyncio.sleep(settings.scan_interval_seconds)
