"""Thin API test using FastAPI's TestClient. The runner's background scan loop is
not disabled outright (main.py's lifespan always starts it), but the collectors it
calls are monkeypatched to fake, instant implementations so the test never touches
the real VM cluster or moto endpoint."""

from __future__ import annotations

import time
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

import eksplain.runner as runner_module
from eksplain.collectors.k8s_snapshot import ClusterSnapshot


def _fake_cluster_snapshot() -> ClusterSnapshot:
    return ClusterSnapshot(k8s_version="v1.27.0-fake", collected_at=datetime.now(UTC))


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(runner_module, "collect_cluster_snapshot", _fake_cluster_snapshot)
    monkeypatch.setattr(runner_module, "collect_aws_snapshot", lambda: None)

    from eksplain.main import app

    with TestClient(app) as test_client:
        yield test_client


def _wait_for_idle(client: TestClient, scan_id: str, timeout_s: float = 5.0) -> dict[str, object]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        body = client.get("/api/scan/status").json()
        if body["state"] == "idle" and body["scan_id"] == scan_id:
            return body
        time.sleep(0.05)
    raise AssertionError(f"scan {scan_id} did not reach idle within {timeout_s}s")


def test_health_endpoint(client: TestClient) -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "version" in body
    assert "k8s_reachable" in body
    assert "aws_reachable" in body


def test_health_endpoint_returns_503_after_consecutive_k8s_failures(client: TestClient) -> None:
    """/api/health must fail readiness/liveness once k8s has been
    unreachable for 2+ consecutive scan attempts, not just report it in the body."""
    from eksplain.runner import store

    # A single failure must not trip it (avoid flapping on one transient hiccup).
    store.k8s_consecutive_failures = 1
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"

    store.k8s_consecutive_failures = 2
    resp = client.get("/api/health")
    assert resp.status_code == 503
    assert resp.json()["status"] == "unreachable"

    # aws_reachable=False alone (k8s fine) must stay a 200 -- partial AWS degrade,
    # not a liveness failure.
    store.k8s_consecutive_failures = 0
    store.aws_reachable = False
    resp = client.get("/api/health")
    assert resp.status_code == 200


def test_scan_trigger_and_findings_flow(client: TestClient) -> None:
    resp = client.post("/api/scan")
    assert resp.status_code == 202
    body = resp.json()
    assert body["scan_id"]
    assert body["started_at"]

    _wait_for_idle(client, body["scan_id"])

    findings_resp = client.get("/api/findings")
    assert findings_resp.status_code == 200
    findings_body = findings_resp.json()
    assert "items" in findings_body
    assert "total" in findings_body

    cluster_resp = client.get("/api/cluster")
    assert cluster_resp.status_code == 200
    cluster_body = cluster_resp.json()
    assert cluster_body["k8s_version"] == "v1.27.0-fake"
    assert 0 <= cluster_body["health_score"] <= 100
    assert cluster_body["cluster_readable"] is True
    assert cluster_body["cluster_error"] is None


def test_cluster_has_no_health_score_when_cluster_unreadable(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed collection leaves no findings, which must not be scored as 100."""

    def _fail() -> ClusterSnapshot:
        raise ConnectionError("connection refused")

    # Let the startup scan finish first, so the POST below starts a fresh one.
    first = client.get("/api/scan/status").json()
    _wait_for_idle(client, first["scan_id"])
    monkeypatch.setattr(runner_module, "collect_cluster_snapshot", _fail)
    _wait_for_idle(client, client.post("/api/scan").json()["scan_id"])

    body = client.get("/api/cluster").json()
    assert body["health_score"] is None
    assert body["cluster_readable"] is False
    assert "connection refused" in body["cluster_error"]


def test_findings_detail_404_for_unknown_id(client: TestClient) -> None:
    resp = client.get("/api/findings/does-not-exist")
    assert resp.status_code == 404


def test_checks_endpoint_lists_phase2_checks(client: TestClient) -> None:
    resp = client.get("/api/checks")
    assert resp.status_code == 200
    ids = {c["id"] for c in resp.json()}
    assert {"pod.crashloop", "pod.oomkilled", "pod.pending.resources"} <= ids


def test_openapi_and_docs_reachable(client: TestClient) -> None:
    assert client.get("/openapi.json").status_code == 200
    assert client.get("/docs").status_code == 200
