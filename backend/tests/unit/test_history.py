from __future__ import annotations

import csv
import io
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import eksplain.runner as runner_module
from eksplain.checks.base import Snapshot
from eksplain.collectors.k8s_snapshot import ClusterSnapshot
from eksplain.config import settings
from eksplain.history import History
from eksplain.models import Category, Finding, MuteScope, ResourceRef, Severity
from eksplain.runner import ScanStore

T0 = datetime.now(UTC) - timedelta(hours=1)


def _at(minutes: int) -> datetime:
    return T0 + timedelta(minutes=minutes)


def _finding(
    name: str,
    check_id: str = "pod.crashloop",
    namespace: str | None = "default",
    severity: Severity = Severity.HIGH,
) -> Finding:
    resource = ResourceRef(kind="Pod", namespace=namespace, name=name)
    return Finding(
        id=Finding.make_id(check_id, resource),
        check_id=check_id,
        title=f"{check_id} on {name}",
        severity=severity,
        category=Category.WORKLOAD,
        resource=resource,
        probable_cause="cause",
        remediation="fix",
        docs_link="docs",
        timestamp=T0,
    )


def _never(check_id: str) -> bool:
    return False


def test_history_survives_a_restart(tmp_path: Path) -> None:
    path = str(tmp_path / "data" / "history.db")
    first = History(path)
    first.record_scan(_at(0), [_finding("a")], _never)
    first.add_mute(_finding("a"), MuteScope.FINDING, "known", None)
    first.close()

    second = History(path)
    second.record_scan(_at(5), [_finding("a")], _never)

    assert second.persistent
    record = second.records()[_finding("a").id]
    assert record.first_seen == _at(0)
    assert [m.reason for m in second.mutes()] == ["known"]


@pytest.mark.parametrize("content", [None, b"this is not a database" * 100])
def test_unusable_database_falls_back_to_memory(tmp_path: Path, content: bytes | None) -> None:
    blocker = tmp_path / "file"
    blocker.write_bytes(content or b"")
    # Either a path below a regular file, or a file that is not a database.
    path = blocker / "history.db" if content is None else blocker

    history = History(str(path))
    history.record_scan(_at(0), [_finding("a")], _never)

    assert not history.persistent
    assert len(history.records()) == 1


def test_changes_resolution_and_return(tmp_path: Path) -> None:
    history = History(":memory:")
    a, b = _finding("a"), _finding("b")
    history.record_scan(_at(0), [a], _never)
    # What the first scan ever finds is the starting point, not news.
    assert history.changes(_at(-10)) == ([], [])

    history.record_scan(_at(1), [a, b], _never)
    new, resolved = history.changes(history.previous_scan_at() or T0)
    assert [r.finding.id for r in new] == [b.id]
    assert resolved == []

    history.record_scan(_at(2), [b], _never)
    new, resolved = history.changes(history.previous_scan_at() or T0)
    assert new == []
    assert [(r.finding.id, r.resolved_at) for r in resolved] == [(a.id, _at(2))]

    history.record_scan(_at(30), [a, b], _never)
    assert history.records()[a.id].first_seen == _at(30)
    assert history.records()[a.id].resolved_at is None
    assert [(p.new, p.resolved) for p in history.points(_at(-1))] == [
        (0, 0),
        (1, 0),
        (0, 1),
        (1, 0),
    ]


def _pod(pod: str, workload: str = "web") -> Finding:
    finding = _finding(pod)
    finding.problem = f"pod.crashloop|default|Deployment|{workload}"
    return finding


def test_a_replaced_pod_is_neither_fixed_nor_new() -> None:
    history = History(":memory:")
    history.record_scan(_at(0), [], _never)
    history.record_scan(_at(1), [_pod("web-1"), _pod("web-2")], _never)
    history.record_scan(_at(2), [_pod("web-2"), _pod("web-3")], _never)
    # A gap before the successor crashes is the same problem still.
    history.record_scan(_at(3), [], _never)
    history.record_scan(_at(8), [_pod("web-4")], _never)

    new, resolved = history.changes(_at(0))
    assert [(r.finding.resource.name, r.first_seen) for r in new] == [("web-4", _at(1))]
    assert resolved == []
    assert history.changes(_at(2)) == ([], [])

    history.record_scan(_at(9), [], _never)
    new, resolved = history.changes(_at(0))
    # Only the pods that had the fault when it ended, not the ones replaced earlier.
    assert (new, [r.finding.resource.name for r in resolved]) == ([], ["web-4"])
    assert [(p.high, p.new, p.resolved) for p in history.points(_at(-1))] == [
        (0, 0, 0),
        (1, 1, 0),
        (1, 0, 0),
        (0, 0, 1),
        (1, 0, 0),
        (0, 0, 1),
    ]


def test_old_history_is_pruned() -> None:
    history = History(":memory:", retention_days=1)
    history.record_scan(_at(0), [_finding("a")], _never)
    history.record_scan(_at(1), [], _never)
    history.record_scan(_at(0) + timedelta(days=2), [], _never)

    assert history.records() == {}
    assert len(history.points(T0 - timedelta(days=5))) == 1


def test_points_are_thinned_without_losing_changes() -> None:
    history = History(":memory:")
    for minute in range(25):
        history.record_scan(_at(minute), [_finding(f"p{minute}")], _never)

    points = history.points(_at(-1), limit=10)

    assert len(points) == 9
    assert points[-1].at == _at(24)
    assert sum(p.new for p in points) == 24
    assert sum(p.resolved for p in points) == 24


def test_mute_scopes_expiry_and_replacement() -> None:
    history = History(":memory:")
    a = _finding("a")
    same_namespace = _finding("b")
    other_namespace = _finding("c", namespace="prod")
    other_check = _finding("a", check_id="pod.oomkilled")
    everything = [a, same_namespace, other_namespace, other_check]

    for scope, expected in (
        (MuteScope.FINDING, [a]),
        (MuteScope.NAMESPACE, [a, same_namespace]),
        (MuteScope.CHECK, [a, same_namespace, other_namespace]),
    ):
        mute = history.add_mute(a, scope, None, None)
        assert [f for f in everything if mute.matches(f)] == expected
        assert history.remove_mute(mute.id)

    history.add_mute(a, MuteScope.FINDING, "first", None)
    history.add_mute(a, MuteScope.FINDING, "second", 1)
    assert [m.reason for m in history.mutes()] == ["second"]
    assert history.mutes(datetime.now(UTC) + timedelta(hours=2)) == []
    assert not history.remove_mute("unknown")


class _Check:
    title = "fake"
    category = Category.WORKLOAD

    def __init__(self, check_id: str) -> None:
        self.id = check_id
        self.names: list[str] = []
        self.broken = False

    def run(self, snapshot: Snapshot) -> list[Finding]:
        if self.broken:
            raise RuntimeError("boom")
        return [_finding(name, check_id=self.id) for name in self.names]


def _cluster() -> ClusterSnapshot:
    return ClusterSnapshot(k8s_version="v1.31.0", collected_at=datetime.now(UTC))


async def test_a_scan_that_could_not_look_resolves_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pods, eks = _Check("pod.crashloop"), _Check("eks.nodegroup")
    pods.names, eks.names = ["a"], ["ng"]
    aws_answers: list[object] = [object()]
    monkeypatch.setattr(settings, "aws_enabled", True)
    monkeypatch.setattr(runner_module, "CHECKS", [pods, eks])
    monkeypatch.setattr(runner_module, "collect_cluster_snapshot", _cluster)
    monkeypatch.setattr(runner_module, "collect_aws_snapshot", lambda *a: aws_answers[0])
    monkeypatch.setattr(runner_module, "Snapshot", lambda **kwargs: None)
    store = ScanStore(History(":memory:"))
    await store.run_scan()

    def _open() -> set[str]:
        return {
            r.finding.check_id for r in store.history.records().values() if r.resolved_at is None
        }

    def _fail() -> ClusterSnapshot:
        raise ConnectionError("refused")

    # The cluster cannot be read.
    monkeypatch.setattr(runner_module, "collect_cluster_snapshot", _fail)
    await store.run_scan()
    assert _open() == {"pod.crashloop", "eks.nodegroup"}

    # AWS cannot be read and a check crashes.
    monkeypatch.setattr(runner_module, "collect_cluster_snapshot", _cluster)
    aws_answers[0] = None
    pods.broken, eks.names = True, []
    await store.run_scan()
    assert {"pod.crashloop", "eks.nodegroup"} <= _open()

    # Everything answers and the faults are gone.
    aws_answers[0] = object()
    pods.broken, pods.names = False, []
    await store.run_scan()
    assert _open() == set()


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    pods = _Check("pod.crashloop")
    pods.names = ["a", "=cmd<script>"]
    monkeypatch.setattr(runner_module, "CHECKS", [pods])
    monkeypatch.setattr(runner_module, "collect_cluster_snapshot", _cluster)
    monkeypatch.setattr(runner_module, "collect_aws_snapshot", lambda *a: None)
    monkeypatch.setattr(settings, "aws_enabled", False)

    from eksplain.main import app

    with TestClient(app) as test_client:
        _scan(test_client)
        yield test_client


def _scan(client: TestClient) -> None:
    scan_id = client.post("/api/scan").json()["scan_id"]
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        body = client.get("/api/scan/status").json()
        if body["state"] == "idle" and body["scan_id"] == scan_id:
            return
        time.sleep(0.02)
    raise AssertionError("scan did not finish")


def test_mute_hides_a_finding_and_lifts_the_score(client: TestClient) -> None:
    finding_id = _finding("a").id
    assert client.get("/api/cluster").json()["health_score"] == 79

    resp = client.post(f"/api/findings/{finding_id}/mute", json={"reason": "known", "hours": 2})
    assert resp.status_code == 201
    mute = resp.json()
    assert (mute["scope"], mute["matching"]) == ("finding", 1)

    cluster = client.get("/api/cluster").json()
    assert (cluster["health_score"], cluster["muted_count"]) == (88, 1)
    assert client.get("/api/findings").json()["total"] == 1
    muted = client.get("/api/findings", params={"muted": "true"}).json()["items"]
    assert [(f["id"], f["mute"]["reason"]) for f in muted] == [(finding_id, "known")]
    assert client.get("/api/findings", params={"muted": "all"}).json()["total"] == 2
    assert [m["id"] for m in client.get("/api/mutes").json()] == [mute["id"]]

    assert client.delete(f"/api/mutes/{mute['id']}").status_code == 204
    assert client.delete(f"/api/mutes/{mute['id']}").status_code == 404
    assert client.get("/api/findings").json()["total"] == 2


def test_mute_rejects_bad_requests(client: TestClient) -> None:
    url = f"/api/findings/{_finding('a').id}/mute"
    assert client.post("/api/findings/nope/mute", json={}).status_code == 404
    assert client.post(url, json={"scope": "cluster"}).status_code == 422
    assert client.post(url, json={"hours": -1}).status_code == 422
    # A cross-site form can post text/plain without a CORS preflight.
    plain = client.post(url, content=b"{}", headers={"Content-Type": "text/plain"})
    assert plain.status_code == 422
    assert client.get("/api/mutes").json() == []


def test_search_history_changes_and_resolved_detail(client: TestClient) -> None:
    assert client.get("/api/findings", params={"q": "SCRIPT"}).json()["total"] == 1
    first = client.get(f"/api/findings/{_finding('a').id}").json()
    assert first["resolved_at"] is None
    assert first["first_seen"]

    runner_module.CHECKS[0].names = ["b"]  # type: ignore[attr-defined]
    _scan(client)

    changes = client.get("/api/changes").json()
    assert [f["resource"]["name"] for f in changes["new"]] == ["b"]
    assert {f["resource"]["name"] for f in changes["resolved"]} == {"a", "=cmd<script>"}
    assert client.get("/api/changes", params={"hours": 1}).json()["new"]
    gone = client.get(f"/api/findings/{_finding('a').id}").json()
    assert gone["resolved_at"]
    assert len(client.get("/api/history").json()["points"]) >= 2
    assert client.get("/api/health").json()["history_persistent"] is False


def test_export_formats(client: TestClient) -> None:
    client.post(f"/api/findings/{_finding('a').id}/mute", json={"reason": "+SUM(1)"})

    page = client.get("/api/export")
    assert page.headers["content-disposition"].startswith('attachment; filename="eksplain-report-')
    assert "&lt;script&gt;" in page.text and "<script>" not in page.text

    text = client.get("/api/export", params={"format": "md"}).text
    assert "Health score: 88/100" in text and "<script>" not in text

    rows = list(csv.DictReader(io.StringIO(client.get("/api/export?format=csv").text)))
    assert [(r["name"], r["muted"]) for r in rows] == [("'=cmd<script>", "no"), ("a", "yes")]
    assert rows[1]["mute_reason"] == "'+SUM(1)"

    data = client.get("/api/export?format=json").json()
    assert (len(data["findings"]), len(data["muted"])) == (1, 1)
    assert client.get("/api/export?format=pdf").status_code == 422
