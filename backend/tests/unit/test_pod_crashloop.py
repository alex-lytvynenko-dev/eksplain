from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from helpers import load_cluster_snapshot

from eksplain.checks.base import Snapshot
from eksplain.checks.pod_crashloop import check
from eksplain.collectors.k8s_snapshot import ContainerState, ContainerStatus, is_crash_looping
from eksplain.models import Severity


def test_crashloop_detected_positive_fixture() -> None:
    cluster = load_cluster_snapshot("pod_crashloop_positive")
    findings = check.run(Snapshot(cluster=cluster))

    assert len(findings) == 1
    finding = findings[0]
    assert finding.check_id == "pod.crashloop"
    assert finding.severity == Severity.HIGH
    assert finding.resource.kind == "Pod"
    assert finding.resource.name == "flaky-app-abc123"
    assert finding.resource.namespace == "default"
    assert finding.evidence["restart_count"] == 7
    assert finding.evidence["last_exit_code"] == 1
    assert finding.evidence["log_excerpt"] == "panic: boom\nexit status 1"


def test_crashloop_clean_fixture_has_no_findings() -> None:
    cluster = load_cluster_snapshot("pod_crashloop_clean")
    findings = check.run(Snapshot(cluster=cluster))

    assert findings == []


_NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def _container(
    state: ContainerState, restarts: int = 3, exit_code: int = 1, reason: str = "Error"
) -> ContainerStatus:
    return ContainerStatus(
        name="app",
        ready=False,
        restart_count=restarts,
        image="app:1",
        state=state,
        last_state=ContainerState(terminated_exit_code=exit_code, terminated_reason=reason),
    )


def _running(minutes: int) -> ContainerState:
    return ContainerState(running_started_at=_NOW - timedelta(minutes=minutes))


@pytest.mark.parametrize(
    ("container", "phase", "looping"),
    [
        # Between two restarts: just started again, or just exited again.
        (_container(_running(1)), "Running", True),
        (_container(ContainerState(terminated_exit_code=1)), "Running", True),
        # A command that keeps ending successfully is restarted all the same.
        (_container(ContainerState(terminated_exit_code=0), exit_code=0), "Running", True),
        # Recovered, restarted only once, restarted by a node reboot, or finished.
        (_container(_running(11)), "Running", False),
        (_container(_running(1), restarts=1), "Running", False),
        (_container(_running(1), reason="Unknown", exit_code=255), "Running", False),
        (_container(ContainerState(terminated_exit_code=0)), "Running", False),
        (_container(ContainerState(terminated_exit_code=1)), "Failed", False),
    ],
)
def test_crash_loop_holds_between_restarts(
    container: ContainerStatus, phase: str, looping: bool
) -> None:
    assert is_crash_looping(container, phase, _NOW) is looping
