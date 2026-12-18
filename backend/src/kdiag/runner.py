"""In-memory scan store, scan runner, background scan loop, and the SSE fan-out
primitive consumed by `api/sse.py`.

Scheduling: a plain `asyncio.create_task` loop on a configurable interval
(`KDIAG_SCAN_INTERVAL_SECONDS`, default 60s) guarded by an `asyncio.Lock` so the
periodic loop and a `POST /api/scan` request can never run overlapping scans
(DECISIONS D8).

`ScanStore.trigger_scan()` starts a scan (or, if one is already running, returns its
status) and returns immediately — it does not await the collectors/checks, so
`POST /api/scan` can respond with `202 {scan_id, started_at}` right away per SPEC §4.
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

from kdiag.checks.base import Snapshot
from kdiag.checks.registry import CHECKS
from kdiag.collectors.aws_collector import collect_aws_snapshot
from kdiag.collectors.aws_snapshot import AwsSnapshot
from kdiag.collectors.k8s_collector import collect_cluster_snapshot
from kdiag.collectors.k8s_snapshot import IRSA_ROLE_ARN_ANNOTATION, ClusterSnapshot
from kdiag.config import settings
from kdiag.models import Finding

logger = structlog.get_logger(__name__)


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
    `GET /api/cluster`. One scan's results fully replace the previous one — no
    history is kept (SPEC only requires "latest", per DECISIONS D8)."""

    def __init__(self) -> None:
        self.findings: list[Finding] = []
        self.status: ScanStatus = ScanStatus()
        self.k8s_reachable: bool = False
        self.aws_reachable: bool = False
        self.last_cluster_snapshot: ClusterSnapshot | None = None
        self.last_aws_snapshot: AwsSnapshot | None = None
        self._lock = asyncio.Lock()
        self._scan_task: asyncio.Task[None] | None = None
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()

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
            self.last_cluster_snapshot = cluster_snapshot
        except Exception as exc:
            self.k8s_reachable = False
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
        if cluster_snapshot is not None:
            snapshot = Snapshot(cluster=cluster_snapshot, aws=aws_snapshot)
            for check in CHECKS:
                try:
                    findings.extend(check.run(snapshot))
                except Exception:
                    # One bad check must not abort the whole scan or drop the other
                    # checks' findings for this pass (Phase 2 spec).
                    logger.error("check_failed", check_id=getattr(check, "id", "?"), exc_info=True)

        self.findings = findings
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
        await self._publish("finding_update", {"findings_count": len(findings)})


store = ScanStore()


async def scan_loop() -> None:
    """Background task: runs a scan, sleeps `KDIAG_SCAN_INTERVAL_SECONDS`, repeats.
    Started from `main.py`'s lifespan and cancelled on shutdown."""
    while True:
        try:
            await store.run_scan()
        except Exception:
            logger.error("scan_loop_iteration_failed", exc_info=True)
        await asyncio.sleep(settings.scan_interval_seconds)
