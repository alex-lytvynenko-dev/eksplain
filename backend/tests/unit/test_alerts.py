from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from eksplain.alerts import Alerter, message, post
from eksplain.config import settings
from eksplain.history import History
from eksplain.models import Category, Finding, MuteScope, ResourceRef, Severity

NOW = datetime.now(UTC)


def _finding(name: str, severity: Severity = Severity.HIGH) -> Finding:
    resource = ResourceRef(kind="Pod", namespace="default", name=name)
    return Finding(
        id=Finding.make_id("pod.crashloop", resource),
        check_id="pod.crashloop",
        title="Pod in CrashLoopBackOff",
        severity=severity,
        category=Category.WORKLOAD,
        resource=resource,
        probable_cause="cause",
        remediation="fix",
        docs_link="docs",
        timestamp=NOW,
    )


class _Receiver:
    def __init__(self) -> None:
        self.bodies: list[dict[str, Any]] = []
        self.status = 200
        receiver = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers["Content-Length"]))
                receiver.bodies.append(json.loads(body))
                self.send_response(receiver.status)
                self.send_header("Location", "/elsewhere")
                self.end_headers()

            def log_message(self, *args: Any) -> None:
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/hook/secret-token"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def receiver(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Receiver]:
    for name in ("no_proxy", "NO_PROXY"):
        monkeypatch.setenv(name, "127.0.0.1")
    hook = _Receiver()
    monkeypatch.setattr(settings, "alert_webhook_url", hook.url)
    monkeypatch.setattr(settings, "alert_delay_seconds", 0)
    yield hook
    hook.server.shutdown()


def _record(history: History, findings: list[Finding], minutes_ago: float = 0) -> None:
    history.record_scan(
        datetime.now(UTC) - timedelta(minutes=minutes_ago), findings, lambda _: False
    )


async def _notify(alerter: Alerter, history: History, findings: list[Finding]) -> None:
    alerter.notify(history, findings, "demo")
    await alerter.wait()


def _names(body: dict[str, Any]) -> list[str]:
    return [f["resource"]["name"] for f in body["findings"]]


async def test_only_new_serious_unmuted_findings_are_sent_once(receiver: _Receiver) -> None:
    history, alerter = History(":memory:"), Alerter()
    old = _finding("old")
    _record(history, [old], minutes_ago=5)
    await _notify(alerter, history, [old])
    assert receiver.bodies == []

    new, minor, muted = _finding("new"), _finding("minor", Severity.LOW), _finding("muted")
    history.add_mute(muted, MuteScope.FINDING, None, None)
    findings = [old, new, minor, muted]
    _record(history, findings)
    await _notify(alerter, history, findings)
    await _notify(alerter, history, findings)

    assert [_names(b) for b in receiver.bodies] == [["new"]]
    assert "1 new problem in demo" in receiver.bodies[0]["text"]
    assert alerter.status().last_sent_at

    # Gone and back again within hours: no second message.
    _record(history, [old])
    _record(history, findings)
    await _notify(alerter, history, findings)
    assert len(receiver.bodies) == 1


async def test_a_failed_send_is_retried_and_hides_the_url(receiver: _Receiver) -> None:
    history, alerter = History(":memory:"), Alerter()
    _record(history, [], minutes_ago=5)
    _record(history, [_finding("a")])

    for status in (500, 302):
        receiver.status = status
        await _notify(alerter, history, [_finding("a")])
        assert alerter.last_error == f"the webhook answered {status}"

    receiver.status = 200
    await _notify(alerter, history, [_finding("a")])
    assert len(receiver.bodies) == 3
    assert alerter.last_error is None


async def test_a_fault_must_last_before_it_is_sent(
    receiver: _Receiver, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "alert_delay_seconds", 120)
    history, alerter = History(":memory:"), Alerter()
    _record(history, [], minutes_ago=600)
    fresh, lasting, ancient = _finding("fresh"), _finding("lasting"), _finding("ancient")
    _record(history, [ancient], minutes_ago=300)
    _record(history, [ancient, lasting], minutes_ago=3)
    _record(history, [ancient, lasting, fresh])

    await _notify(alerter, history, [ancient, lasting, fresh])

    assert [_names(b) for b in receiver.bodies] == [["lasting"]]


async def test_one_line_per_problem_and_no_repeat_for_a_new_pod(receiver: _Receiver) -> None:
    def _pod(name: str) -> Finding:
        finding = _finding(name)
        finding.problem = "pod.crashloop|default|Deployment|web"
        return finding

    history, alerter = History(":memory:"), Alerter()
    _record(history, [], minutes_ago=5)
    _record(history, [_pod("web-1"), _pod("web-2")])
    await _notify(alerter, history, [_pod("web-1"), _pod("web-2")])
    _record(history, [_pod("web-3")])
    await _notify(alerter, history, [_pod("web-3")])

    assert len(receiver.bodies) == 1
    assert receiver.bodies[0]["text"].splitlines()[1] == (
        "• [high] web keeps crashing (default, 2 pods)"
    )
    assert len(receiver.bodies[0]["problems"][0]["finding_ids"]) == 2


def test_message_escapes_cluster_text_and_is_cut_short() -> None:
    payload = message([_finding(f"<!channel>{i}") for i in range(25)], None)

    assert "<!channel>" not in payload["text"]
    assert payload["text"].endswith("and 5 more")
    assert len(payload["findings"]) == 25


@pytest.mark.parametrize("url", ["file:///etc/passwd", "https://", "http://127.0.0.1:1/secret"])
def test_errors_never_contain_the_url(url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    with pytest.raises(RuntimeError) as error:
        post(url, {})
    assert "secret" not in str(error.value) and "passwd" not in str(error.value)


def test_alert_endpoints(receiver: _Receiver, monkeypatch: pytest.MonkeyPatch) -> None:
    from eksplain.main import app

    client = TestClient(app)  # not entered, so no scan runs
    status = client.get("/api/alerts")
    assert status.json()["configured"] is True
    assert "secret-token" not in status.text
    assert client.post("/api/alerts/test").status_code == 422
    assert client.post("/api/alerts/test", json={}).json()["last_error"] is None
    assert "Test message" in receiver.bodies[0]["text"]

    monkeypatch.setattr(settings, "alert_webhook_url", None)
    assert client.post("/api/alerts/test", json={}).status_code == 409


def test_history_from_the_first_version_is_upgraded(tmp_path: Path) -> None:
    path = tmp_path / "history.db"
    db = sqlite3.connect(path)
    db.execute(
        "CREATE TABLE scans (at TEXT PRIMARY KEY, health_score INTEGER NOT NULL, "
        "critical INTEGER NOT NULL, high INTEGER NOT NULL, medium INTEGER NOT NULL, "
        "low INTEGER NOT NULL, info INTEGER NOT NULL, new INTEGER NOT NULL, "
        "resolved INTEGER NOT NULL)"
    )
    db.execute("INSERT INTO scans VALUES (?, 90, 0, 1, 0, 0, 0, 0, 0)", (NOW.isoformat(),))
    db.commit()
    db.close()

    history = History(str(path))
    history.record_scan(
        NOW + timedelta(seconds=1), [], lambda _: False, aws_skipped=True, failed_checks=2
    )

    assert history.persistent
    points = history.points(NOW - timedelta(days=1))
    assert [(p.aws_skipped, p.failed_checks) for p in points] == [(False, 0), (True, 2)]
