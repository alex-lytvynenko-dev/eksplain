from __future__ import annotations

import time
from datetime import UTC, datetime

import pytest

import eksplain.runner as runner_module
from eksplain.checks.base import Snapshot
from eksplain.collectors.k8s_snapshot import ClusterSnapshot
from eksplain.models import Category, Finding, ResourceRef, Severity
from eksplain.runner import ScanState, ScanStore


class _OkCheck:
    id = "test.ok"
    title = "OK check"
    category = Category.WORKLOAD

    def run(self, snapshot: Snapshot) -> list[Finding]:
        resource = ResourceRef(kind="Pod", namespace="default", name="ok-pod")
        return [
            Finding(
                id=Finding.make_id(self.id, resource),
                check_id=self.id,
                title=self.title,
                severity=Severity.LOW,
                category=self.category,
                resource=resource,
                evidence={},
                probable_cause="n/a",
                remediation="n/a",
                docs_link="n/a",
                timestamp=datetime.now(UTC),
            )
        ]


class _BrokenCheck:
    id = "test.broken"
    title = "Broken check"
    category = Category.WORKLOAD

    def run(self, snapshot: Snapshot) -> list[Finding]:
        raise RuntimeError("boom")


def _fake_cluster_snapshot() -> ClusterSnapshot:
    return ClusterSnapshot(k8s_version="v1.27.0", collected_at=datetime.now(UTC))


def _slow_fake_cluster_snapshot() -> ClusterSnapshot:
    # Runs inside run_in_threadpool; the sleep keeps the scan RUNNING long enough
    # for the test to observe and assert the overlap-guard behaviour deterministically.
    time.sleep(0.2)
    return _fake_cluster_snapshot()


async def test_scan_completes_and_isolates_a_failing_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner_module, "collect_cluster_snapshot", _fake_cluster_snapshot)
    monkeypatch.setattr(runner_module, "collect_aws_snapshot", lambda *args, **kwargs: None)
    monkeypatch.setattr(runner_module, "CHECKS", [_OkCheck(), _BrokenCheck()])

    store = ScanStore()
    status = await store.run_scan()

    assert status.state == ScanState.IDLE
    assert status.error is None
    assert status.findings_count == 1
    assert len(store.findings) == 1
    assert store.findings[0].check_id == "test.ok"
    assert store.k8s_reachable is True
    assert store.aws_reachable is False


async def test_aws_unreachable_finding_emitted_when_aws_endpoint_configured_but_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """if AWS was actually configured/attempted this scan and
    collection came back None, emit the info-severity eks.aws_unreachable finding
    instead of silently producing zero EKS findings."""
    from eksplain.config import settings

    monkeypatch.setattr(settings, "aws_endpoint_url", "http://example.invalid:5005")
    monkeypatch.setattr(runner_module, "collect_cluster_snapshot", _fake_cluster_snapshot)
    monkeypatch.setattr(runner_module, "collect_aws_snapshot", lambda *args, **kwargs: None)
    monkeypatch.setattr(runner_module, "CHECKS", [])

    store = ScanStore()
    status = await store.run_scan()

    assert status.findings_count == 1
    assert store.findings[0].check_id == "eks.aws_unreachable"
    assert store.findings[0].severity == Severity.INFO


async def test_aws_unreachable_finding_not_emitted_when_aws_never_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A k8s-only deployment (no EKSPLAIN_AWS_ENDPOINT_URL at all) must not get a
    finding every single scan forever -- that's a deliberate choice, not a failure."""
    from eksplain.config import settings

    monkeypatch.setattr(settings, "aws_endpoint_url", None)
    monkeypatch.setattr(runner_module, "collect_cluster_snapshot", _fake_cluster_snapshot)
    monkeypatch.setattr(runner_module, "collect_aws_snapshot", lambda *args, **kwargs: None)
    monkeypatch.setattr(runner_module, "CHECKS", [])

    store = ScanStore()
    status = await store.run_scan()

    assert status.findings_count == 0


async def test_overlapping_trigger_returns_in_flight_status(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner_module, "collect_cluster_snapshot", _slow_fake_cluster_snapshot)
    monkeypatch.setattr(runner_module, "collect_aws_snapshot", lambda *args, **kwargs: None)
    monkeypatch.setattr(runner_module, "CHECKS", [_OkCheck()])

    store = ScanStore()
    first = await store.trigger_scan()
    second = await store.trigger_scan()

    # The second call must not start a brand new scan while one is in flight.
    assert second.scan_id == first.scan_id
    assert second.state == ScanState.RUNNING

    assert store._scan_task is not None
    await store._scan_task
    assert store.status.state == ScanState.IDLE
