from __future__ import annotations

from datetime import UTC, datetime

import pytest

from eksplain.api import screens
from eksplain.collectors.k8s_snapshot import ClusterSnapshot, NodeInfo, PodInfo
from eksplain.models import Category, Finding, ResourceRef, Severity
from eksplain.runner import ScanStore


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> ScanStore:
    store = ScanStore()
    monkeypatch.setattr(screens, "store", store)
    return store


def _pod(name: str, **fields: object) -> PodInfo:
    return PodInfo.model_validate(
        {"name": name, "namespace": "shop", "phase": "Running", "node_name": "n1", **fields}
    )


def _finding(check_id: str) -> Finding:
    resource = ResourceRef(kind="Pod", namespace="shop", name="a")
    return Finding(
        id=Finding.make_id(check_id, resource),
        check_id=check_id,
        title="t",
        severity=Severity.HIGH,
        category=Category.WORKLOAD,
        resource=resource,
        probable_cause="",
        remediation="",
        docs_link="",
        timestamp=datetime.now(UTC),
    )


@pytest.mark.parametrize(
    ("owner_kind", "owner_name", "expected"),
    [
        ("ReplicaSet", "checkout-api-7d9f8b6c5", ("Deployment", "checkout-api")),
        ("Job", "backup-28931220", ("CronJob", "backup")),
        ("Job", "migrate-users", ("Job", "migrate-users")),
        ("StatefulSet", "postgres", ("StatefulSet", "postgres")),
        (None, None, ("Pod", "pod-1")),
    ],
)
def test_workload_of(
    owner_kind: str | None, owner_name: str | None, expected: tuple[str, str]
) -> None:
    pod = _pod("pod-1", owner_kind=owner_kind, owner_name=owner_name)
    assert screens.workload_of(pod) == expected


async def test_map_places_pods_and_leaves_out_finished_ones(store: ScanStore) -> None:
    store.cluster_readable = True
    store.last_cluster_snapshot = ClusterSnapshot(
        k8s_version="v1",
        collected_at=datetime.now(UTC),
        nodes=[NodeInfo(name="n1", conditions={"Ready": "True", "DiskPressure": "True"})],
        pods=[
            _pod("b"),
            _pod("a"),
            _pod("done", phase="Succeeded"),
            _pod("new", phase="Pending", node_name=None),
        ],
    )
    result = await screens.get_map()
    assert [p.name for p in result.nodes[0].pods] == ["a", "b"]
    assert result.nodes[0].ready
    assert result.nodes[0].pressures == ["DiskPressure"]
    assert [p.name for p in result.waiting] == ["new"]

    # An old snapshot must not be drawn as the current cluster.
    store.cluster_readable = False
    assert (await screens.get_map()).nodes == []


async def _results(store: ScanStore) -> dict[str, str]:
    return {check.id: check.result.value for check in await screens.list_checks()}


async def test_check_results(store: ScanStore, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(screens.settings, "aws_enabled", True)
    assert set((await _results(store)).values()) == {"not_run"}

    store.cluster_readable = True
    store.failed_checks = {"pod.probes"}
    store.findings = [_finding("pod.crashloop")]
    results = await _results(store)
    assert results["pod.crashloop"] == "problems"
    assert results["pod.probes"] == "failed"
    assert results["pod.oomkilled"] == "passed"
    # AWS was not read: a check that needs it must not look passed.
    assert {k for k, v in results.items() if v == "skipped"} == screens.NEEDS_AWS
    assert results["eks.cni.ip_exhaustion"] == "partial"
    assert results["eks.ebs_csi"] == "passed"

    store.aws_reachable = True
    assert (await _results(store))["eks.version"] == "passed"

    store.cluster_readable = False
    assert set((await _results(store)).values()) == {"skipped"}
