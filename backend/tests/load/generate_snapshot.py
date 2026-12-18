"""Synthetic ClusterSnapshot generator for the Phase 6 load test (see
`test_load.py`). Not a fixture file (unlike `tests/fixtures/*.json`) because the
shape needs to scale with a `pod_count` parameter rather than being hand-authored.

Produces a snapshot with a realistic, non-sparse event list: REVIEW.md's own R12
write-up specifically warns that a 1000-pod fixture with a handful of events
"would not exercise [the per-pod event-correlation] path at all" — so this
generator deliberately puts ~10% of pods into Pending/restarting states, each with
2-5 correlated events, on top of baseline Scheduled+Pulled events for every healthy
pod, so `pod.pending.resources`, `pod.pending.scheduling`, and `pod.probes` (the
three checks R12 flagged) all have real candidate x event volume to work through.
"""

from __future__ import annotations

from datetime import UTC, datetime

from kdiag.collectors.k8s_snapshot import (
    ClusterSnapshot,
    ContainerState,
    ContainerStatus,
    EventInfo,
    PodInfo,
)

# A single fixed reference time for every event/pod timestamp in this generator.
# Deliberately NOT wall-clock `datetime.now()` -- this snapshot must stay valid
# (all events mutually "recent" for pod.probes' R1 recency window) regardless of
# when the test suite actually runs.
_BASE_TIME = datetime(2026, 1, 1, tzinfo=UTC)

_NAMESPACE_COUNT = 20
_NODE_COUNT = 50


def _namespace(i: int) -> str:
    return f"load-ns-{i % _NAMESPACE_COUNT}"


def generate_synthetic_cluster_snapshot(pod_count: int = 1200) -> ClusterSnapshot:
    """Build a synthetic `ClusterSnapshot` with `pod_count` pods (default 1200,
    comfortably over SPEC's "1000+" requirement) split:
      - ~90% healthy/Running, each with 2 baseline (non-matching) events.
      - ~10% abnormal, evenly split across Pending-insufficient-resources,
        Pending-scheduling-constraint, and restarting/probe-failing, each with
        2-5 correlated Warning events (deterministic, not random, for a
        reproducible event count across runs).
    """
    abnormal_count = int(pod_count * 0.10)
    third = abnormal_count // 3
    pending_resources_count = third
    pending_scheduling_count = third
    probes_count = abnormal_count - 2 * third
    healthy_count = pod_count - abnormal_count

    pods: list[PodInfo] = []
    events: list[EventInfo] = []

    def _correlated_events(
        name: str, namespace: str, reason: str, event_type: str, message: str, n: int
    ) -> None:
        for k in range(n):
            events.append(
                EventInfo(
                    namespace=namespace,
                    reason=reason,
                    type=event_type,
                    message=message,
                    involved_kind="Pod",
                    involved_name=name,
                    count=k + 1,
                    last_timestamp=_BASE_TIME,
                )
            )

    for i in range(healthy_count):
        name = f"healthy-pod-{i}"
        namespace = _namespace(i)
        pods.append(
            PodInfo(
                name=name,
                namespace=namespace,
                uid=f"uid-healthy-{i}",
                phase="Running",
                node_name=f"node-{i % _NODE_COUNT}",
                labels={"app": "load-healthy"},
                owner_kind="ReplicaSet",
                owner_name=f"healthy-rs-{i % 100}",
                containers=[
                    ContainerStatus(
                        name="main",
                        ready=True,
                        restart_count=0,
                        image="busybox:1.36",
                        state=ContainerState(running_started_at=_BASE_TIME),
                        last_state=ContainerState(),
                    )
                ],
                start_time=_BASE_TIME,
                creation_timestamp=_BASE_TIME,
            )
        )
        # Baseline, non-matching events -- realistic volume, not sparse, but never
        # match any check's Warning/FailedScheduling/Unhealthy pattern.
        events.append(
            EventInfo(
                namespace=namespace,
                reason="Scheduled",
                type="Normal",
                message=f"Successfully assigned {namespace}/{name} to node-{i % _NODE_COUNT}",
                involved_kind="Pod",
                involved_name=name,
                count=1,
                last_timestamp=_BASE_TIME,
            )
        )
        events.append(
            EventInfo(
                namespace=namespace,
                reason="Pulled",
                type="Normal",
                message="Container image already present on machine",
                involved_kind="Pod",
                involved_name=name,
                count=1,
                last_timestamp=_BASE_TIME,
            )
        )

    for i in range(pending_resources_count):
        name = f"pending-resources-pod-{i}"
        namespace = _namespace(i)
        pods.append(
            PodInfo(
                name=name,
                namespace=namespace,
                uid=f"uid-pending-resources-{i}",
                phase="Pending",
                node_name=None,
                labels={"app": "load-pending-resources"},
                owner_kind="ReplicaSet",
                owner_name=f"pending-resources-rs-{i}",
                containers=[
                    ContainerStatus(
                        name="main",
                        ready=False,
                        restart_count=0,
                        image="busybox:1.36",
                        state=ContainerState(waiting_reason="Pending"),
                        last_state=ContainerState(),
                    )
                ],
                start_time=None,
                creation_timestamp=_BASE_TIME,
            )
        )
        _correlated_events(
            name,
            namespace,
            "FailedScheduling",
            "Warning",
            "0/50 nodes are available: 50 Insufficient cpu.",
            2 + (i % 4),
        )

    for i in range(pending_scheduling_count):
        name = f"pending-scheduling-pod-{i}"
        namespace = _namespace(i)
        pods.append(
            PodInfo(
                name=name,
                namespace=namespace,
                uid=f"uid-pending-scheduling-{i}",
                phase="Pending",
                node_name=None,
                labels={"app": "load-pending-scheduling"},
                owner_kind="ReplicaSet",
                owner_name=f"pending-scheduling-rs-{i}",
                containers=[
                    ContainerStatus(
                        name="main",
                        ready=False,
                        restart_count=0,
                        image="busybox:1.36",
                        state=ContainerState(waiting_reason="Pending"),
                        last_state=ContainerState(),
                    )
                ],
                start_time=None,
                creation_timestamp=_BASE_TIME,
            )
        )
        _correlated_events(
            name,
            namespace,
            "FailedScheduling",
            "Warning",
            "0/50 nodes are available: 50 node(s) didn't match node selector.",
            2 + (i % 4),
        )

    for i in range(probes_count):
        name = f"probes-pod-{i}"
        namespace = _namespace(i)
        pods.append(
            PodInfo(
                name=name,
                namespace=namespace,
                uid=f"uid-probes-{i}",
                phase="Running",
                node_name=f"node-{i % _NODE_COUNT}",
                labels={"app": "load-probes"},
                owner_kind="ReplicaSet",
                owner_name=f"probes-rs-{i}",
                containers=[
                    ContainerStatus(
                        name="main",
                        ready=False,
                        restart_count=3 + (i % 5),
                        image="busybox:1.36",
                        state=ContainerState(running_started_at=_BASE_TIME),
                        last_state=ContainerState(
                            terminated_reason="Error", terminated_exit_code=1
                        ),
                    )
                ],
                start_time=_BASE_TIME,
                creation_timestamp=_BASE_TIME,
            )
        )
        _correlated_events(
            name,
            namespace,
            "Unhealthy",
            "Warning",
            "Liveness probe failed: HTTP probe failed with statuscode: 500",
            2 + (i % 4),
        )

    return ClusterSnapshot(
        k8s_version="v1.27.0",
        pods=pods,
        events=events,
        collected_at=_BASE_TIME,
    )
