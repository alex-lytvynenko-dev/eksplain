from __future__ import annotations

from helpers import snapshot_of

from eksplain.checks.deployment_rollout import check

_STALLED = {"type": "Progressing", "status": "False", "reason": "ProgressDeadlineExceeded"}


def _deployment(*conditions: dict[str, str]) -> dict[str, object]:
    return {
        "kind": "Deployment",
        "name": "web",
        "namespace": "shop",
        "desired_replicas": 2,
        "conditions": list(conditions),
    }


def _pod(waiting_reason: str | None) -> dict[str, object]:
    return {
        "name": "web-7d9c5b6f8-abcde",
        "namespace": "shop",
        "phase": "Running",
        "node_name": "node-1",
        "owner_kind": "ReplicaSet",
        "owner_name": "web-7d9c5b6f8",
        "containers": [
            {
                "name": "app",
                "ready": False,
                "restart_count": 0,
                "image": "app:2",
                "state": {"waiting_reason": waiting_reason},
                "last_state": {},
            }
        ],
    }


def test_stalled_rollout_detected() -> None:
    snapshot = snapshot_of(workloads=[_deployment(_STALLED)], pods=[_pod(None)])

    assert [f.resource.name for f in check.run(snapshot)] == ["web"]


def test_replica_failure_detected() -> None:
    failure = {"type": "ReplicaFailure", "status": "True", "message": "exceeded quota"}
    [finding] = check.run(snapshot_of(workloads=[_deployment(failure)]))

    assert finding.evidence["message"] == "exceeded quota"


def test_not_repeated_when_the_pods_show_the_cause() -> None:
    snapshot = snapshot_of(workloads=[_deployment(_STALLED)], pods=[_pod("ImagePullBackOff")])

    assert check.run(snapshot) == []


def test_progressing_deployment_not_flagged() -> None:
    going = {"type": "Progressing", "status": "True", "reason": "ReplicaSetUpdated"}

    assert check.run(snapshot_of(workloads=[_deployment(going)])) == []
