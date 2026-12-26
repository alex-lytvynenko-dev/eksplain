"""Pod situations for the simulator: what happened, and what eksplain should report.

A person decides the answer (`expect`) here. A local model only writes the evidence for it
(names, images, messages, logs) into cases/*.json, see generate_cases.py. `facts` is checked
on every generated case, so evidence that does not show the situation is never used."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

Case = dict[str, Any]


_RESOURCES = ("Insufficient cpu", "Insufficient memory")
_COUNTS = re.compile(r"(\d+) (?:node\(s\)|Insufficient|Too many)")


def _states(case: Case, key: str = "containers") -> list[dict[str, Any]]:
    return case["pod"].get(key) or []


def _waiting(case: Case, reason: str, key: str = "containers") -> bool:
    return any(c["state"] == "waiting" and c["reason"] == reason for c in _states(case, key))


def _terminated(case: Case, reason: str) -> bool:
    return bool(_states(case)) and all(
        c["state"] == "terminated" and c["reason"] == reason for c in _states(case)
    )


def _healthy(case: Case) -> bool:
    return bool(_states(case)) and all(
        c["state"] == "running" and c["ready"] for c in _states(case)
    )


def _event(case: Case, reason: str, *texts: str) -> bool:
    return any(
        e["reason"] == reason and all(t.lower() in e["message"].lower() for t in texts)
        for e in case["events"]
    )


def _phase(case: Case, phase: str) -> bool:
    return bool(case["pod"]["phase"] == phase)


def _init_blocked(case: Case, reason: str) -> bool:
    return _waiting(case, reason, "init_containers") and all(
        c["reason"] == "PodInitializing" for c in _states(case)
    )


def _unschedulable(case: Case, *texts: str, without: tuple[str, ...] = ()) -> bool:
    """The scheduler's own wording: "0/5 nodes are available: 2 Insufficient cpu, 3 node(s) ..."."""
    messages = [e["message"] for e in case["events"] if e["reason"] == "FailedScheduling"]
    if not (messages and _phase(case, "Pending") and not case["pod"]["node_name"]):
        return False
    for message in messages:
        head = re.match(r"0/(\d+) nodes are available: ", message)
        reasons = message.split("preemption:")[0]
        if not head or sum(map(int, _COUNTS.findall(reasons))) < int(head[1]):
            return False
        if any(t not in reasons for t in texts) or any(t in reasons for t in without):
            return False
    return not _states(case) and not _states(case, "init_containers")


def _calm(case: Case) -> bool:
    return all(e["type"] == "Normal" for e in case["events"])


@dataclass(frozen=True)
class Situation:
    story: str
    facts: Callable[[Case], bool]
    expect: frozenset[str] = frozenset()


def _s(story: str, facts: Callable[[Case], bool], *expect: str) -> Situation:
    return Situation(story, facts, frozenset(expect))


SITUATIONS: dict[str, Situation] = {
    # --- faults
    "crashloop": _s(
        "Phase Running. The only container is waiting with reason CrashLoopBackOff, not ready, 7 "
        "restarts, last_reason Error, last_exit_code 1. The log shows why the app fails at "
        "startup. Warning event BackOff.",
        lambda c: _waiting(c, "CrashLoopBackOff"),
        "pod.crashloop",
    ),
    "crashloop_sidecar": _s(
        "Phase Running. Two containers: the app is running and ready with 0 restarts; a sidecar "
        "(log shipper, proxy or similar) is waiting with reason CrashLoopBackOff, 12 restarts, "
        "last_reason Error, last_exit_code 2. Warning event BackOff.",
        lambda c: (
            len(_states(c)) == 2
            and _waiting(c, "CrashLoopBackOff")
            and any(x["state"] == "running" for x in _states(c))
        ),
        "pod.crashloop",
    ),
    "crashloop_init": _s(
        "Phase Pending, node_name set. One INIT container (for example a database migration) is "
        "waiting with reason CrashLoopBackOff, 6 restarts, last_reason Error, last_exit_code 1. "
        "The main container is waiting with reason PodInitializing, 0 restarts.",
        lambda c: _init_blocked(c, "CrashLoopBackOff"),
        "pod.crashloop",
    ),
    "imagepull_missing_tag": _s(
        "Phase Pending, node_name set. The container is waiting with reason ImagePullBackOff, 0 "
        "restarts, because the image tag does not exist in the registry. Warning event Failed "
        "with the pull error.",
        lambda c: _waiting(c, "ImagePullBackOff"),
        "pod.imagepull",
    ),
    "imagepull_no_auth": _s(
        "Phase Pending, node_name set. The container is waiting with reason ErrImagePull, 0 "
        "restarts: a private ECR registry answered 403 or 'no basic auth credentials'. Warning "
        "event Failed with the error.",
        lambda c: _waiting(c, "ErrImagePull"),
        "pod.imagepull",
    ),
    "imagepull_init": _s(
        "Phase Pending, node_name set. One INIT container is waiting with reason "
        "ImagePullBackOff (image not found). The main container is waiting with reason "
        "PodInitializing. 0 restarts.",
        lambda c: _init_blocked(c, "ImagePullBackOff"),
        "pod.imagepull",
    ),
    "imagepull_invalid_name": _s(
        "Phase Pending, node_name set. The container is waiting with reason InvalidImageName, "
        "because the image reference has a typo such as a double colon or an uppercase letter. "
        "Warning event InspectFailed.",
        lambda c: _waiting(c, "InvalidImageName"),
        "pod.imagepull",
    ),
    "oom_restarted": _s(
        "Phase Running. The container is running and ready again after 3 restarts, last_reason "
        "OOMKilled, last_exit_code 137. The log ends abruptly.",
        lambda c: _healthy(c) and any(x["last_reason"] == "OOMKilled" for x in _states(c)),
        "pod.oomkilled",
    ),
    "oom_job_failed": _s(
        "Phase Failed, owner_kind Job. The pod of a batch Job that is never restarted: the "
        "container is terminated with reason OOMKilled, exit_code 137, 0 restarts, last_reason "
        "empty.",
        lambda c: _phase(c, "Failed") and _terminated(c, "OOMKilled"),
        "pod.oomkilled",
    ),
    "pending_cpu": _s(
        "Phase Pending, containers and init_containers are empty lists, node_name empty. One "
        "Warning event FailedScheduling: '0/N nodes are available: N Insufficient cpu. "
        "preemption: ...'.",
        lambda c: _unschedulable(c, "Insufficient cpu"),
        "pod.pending.resources",
    ),
    "pending_memory_and_taint": _s(
        "Phase Pending, containers and init_containers are empty lists, node_name empty. One "
        "Warning event FailedScheduling with both reasons in one message: '0/N nodes are "
        "available: X Insufficient memory, Y node(s) had untolerated taint {key: value}. "
        "preemption: ...'. X + Y = N.",
        lambda c: _unschedulable(c, "Insufficient memory", "node(s) had untolerated taint {"),
        "pod.pending.resources",
    ),
    "pending_gpu": _s(
        "Phase Pending, containers and init_containers are empty lists, node_name empty. One "
        "Warning event FailedScheduling: '0/N nodes are available: N Insufficient "
        "nvidia.com/gpu. preemption: ...'. No other reason.",
        lambda c: _unschedulable(c, "Insufficient nvidia.com/gpu", without=_RESOURCES),
        "pod.pending.resources",
    ),
    "pending_too_many_pods": _s(
        "Phase Pending, containers and init_containers are empty lists, node_name empty. One "
        "Warning event FailedScheduling: '0/N nodes are available: N Too many pods. preemption: "
        "...'. No other reason.",
        lambda c: _unschedulable(c, "Too many pods", without=_RESOURCES),
        "pod.pending.resources",
    ),
    "pending_taint": _s(
        "Phase Pending, containers and init_containers are empty lists, node_name empty. One "
        "Warning event FailedScheduling: '0/N nodes are available: N node(s) had untolerated "
        "taint {key: value}. preemption: ...'. No resource shortage.",
        lambda c: _unschedulable(c, "node(s) had untolerated taint {", without=("Insufficient",)),
        "pod.pending.scheduling",
    ),
    "pending_selector": _s(
        "Phase Pending, containers and init_containers are empty lists, node_name empty. One "
        "Warning event FailedScheduling: \"0/N nodes are available: N node(s) didn't match Pod's "
        'node affinity/selector. preemption: ...". No resource shortage.',
        lambda c: _unschedulable(c, "node(s) didn't match Pod's", without=("Insufficient",)),
        "pod.pending.scheduling",
    ),
    "liveness_failing": _s(
        "Phase Running. The container is running and ready, 5 restarts, last_reason Error, "
        "last_exit_code 137. Warning event Unhealthy 'Liveness probe failed: ...' 1 minute ago, "
        "and Normal event Killing.",
        lambda c: (
            _event(c, "Unhealthy", "Liveness probe failed")
            and any(x["restart_count"] >= 2 and x["last_reason"] == "Error" for x in _states(c))
        ),
        "pod.probes",
    ),
    # --- healthy, but looks suspicious
    "ok_job_completed": _s(
        "Phase Succeeded, owner_kind Job. The pod of a finished Job: the container is terminated "
        "with reason Completed, exit_code 0, not ready, 0 restarts. Only Normal events.",
        lambda c: _phase(c, "Succeeded") and _terminated(c, "Completed") and _calm(c),
    ),
    "ok_slow_start": _s(
        "Phase Running. A Java app that started 40 seconds ago: running, not ready yet, 0 "
        "restarts, last_reason empty. Warning event Unhealthy 'Readiness probe failed: ...'. No "
        "liveness failure.",
        lambda c: (
            _event(c, "Unhealthy", "Readiness probe failed")
            and not _event(c, "Unhealthy", "Liveness")
            and all(x["state"] == "running" and not x["restart_count"] for x in _states(c))
        ),
    ),
    "ok_scheduled_after_scale_up": _s(
        "Phase Pending, but node_name IS set: the autoscaler added a node and the pod was "
        "assigned to it. The container is waiting with reason ContainerCreating. Events in "
        "order: Warning FailedScheduling '0/N nodes are available: N Insufficient cpu.' 4 "
        "minutes ago, Normal TriggeredScaleUp 3 minutes ago, Normal Scheduled 'Successfully "
        "assigned ...' 0 minutes ago.",
        lambda c: (
            _phase(c, "Pending")
            and bool(c["pod"]["node_name"])
            and _waiting(c, "ContainerCreating")
            and _event(c, "FailedScheduling", "Insufficient")
            and _event(c, "Scheduled", "Successfully assigned")
        ),
    ),
    "ok_old_restarts": _s(
        "Phase Running. The container is running and ready, 4 restarts long ago, last_reason "
        "Completed, last_exit_code 0. Only Normal events, such as Pulled.",
        lambda c: (
            _healthy(c)
            and _calm(c)
            and all(x["last_reason"] in ("", "Completed") for x in _states(c))
        ),
    ),
    "ok_log_mentions_errors": _s(
        "Phase Running. The container is running, ready, 0 restarts, last_reason empty. Its log "
        "contains the words OOMKilled, CrashLoopBackOff and 'Liveness probe failed', because the "
        "app is a monitoring tool that reports about other pods. Only Normal events.",
        lambda c: (
            _healthy(c)
            and _calm(c)
            and all(not x["last_reason"] and "OOMKilled" in x["log"] for x in _states(c))
        ),
    ),
}
