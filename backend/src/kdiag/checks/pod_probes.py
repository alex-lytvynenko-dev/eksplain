"""pod.probes — detects containers whose liveness probe keeps failing.

Detection: container `restart_count >= 2` AND at least one `Warning`/`Unhealthy`
event for that pod whose message mentions a liveness probe failure (substring
`"liveness probe failed"`, case-insensitive) AND that event is "recent" (see below,
REVIEW.md R1).

Threshold choice (restartCount >= 2, not a higher number): kubelet's restart backoff
is exponential (10s/20s/40s/80s/160s/300s-max) regardless of *why* the container
restarted, and Phase 2's pod.crashloop scenario already needed ~5 minutes of
wall-clock budget to reach even 1-2 restarts (see `tests/e2e/check_scenarios.py`'s
~5-minute retry budget). A naive high restart-count threshold (e.g. >=5, as a literal
reading of PLAN.md's "default 5" might suggest) could need 10+ minutes to converge
live. Requiring restartCount >= 2 *and* a corroborating Unhealthy/liveness event
keeps this check specific (an isolated restart_count>=2 with no probe-failure event
is NOT flagged — that's more likely a crash already covered by pod.crashloop) while
staying convergent within the existing e2e retry budget.

Recency window (REVIEW.md R1): Kubernetes Events have a cluster-wide TTL (~1h by
default), and `restart_count` never decreases, so without a recency bound a single
transient probe blip would keep firing this check for up to ~1h after the problem
self-healed. Rather than depending on wall-clock `datetime.now()` (which would make
this check impure and break fixed-timestamp test fixtures as real time passes),
"recent" is judged relative to the newest `last_timestamp` seen anywhere in this
scan's own `snapshot.cluster.events` — a reference point intrinsic to the snapshot,
not the wall clock. An Unhealthy/liveness event within `settings.probe_event_recency_s`
(default 900s/15min) of that reference still counts; anything older is treated as
stale and ignored. If no event anywhere in the snapshot carries a timestamp, there is
nothing to judge staleness against, so this soft-degrades to the old (unbounded)
behaviour rather than assuming every event is stale.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from kdiag.checks.base import Snapshot, index_events_by_pod
from kdiag.collectors.k8s_snapshot import EventInfo
from kdiag.config import settings
from kdiag.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "pod.probes"
DOCS_LINK = "docs/checks.md#podprobes"
_RESTART_THRESHOLD = 2
_LIVENESS_MARKER = "liveness probe failed"


def _is_liveness_unhealthy_event(event: EventInfo, pod_name: str, pod_namespace: str) -> bool:
    return (
        event.type == "Warning"
        and event.reason == "Unhealthy"
        and event.involved_kind == "Pod"
        and event.involved_name == pod_name
        and event.namespace == pod_namespace
        and _LIVENESS_MARKER in event.message.lower()
    )


def _newest_event_timestamp(events: list[EventInfo]) -> datetime | None:
    timestamps = [e.last_timestamp for e in events if e.last_timestamp is not None]
    return max(timestamps) if timestamps else None


def _is_recent(event: EventInfo, reference_time: datetime | None) -> bool:
    if reference_time is None:
        # Nothing in the snapshot has a timestamp to judge staleness against —
        # don't assume stale (soft-degrade to the pre-R1 behaviour).
        return True
    if event.last_timestamp is None:
        return False
    age = reference_time - event.last_timestamp
    return age <= timedelta(seconds=settings.probe_event_recency_s)


class PodProbesCheck:
    id = CHECK_ID
    title = "Pod failing liveness probe repeatedly"
    category = Category.WORKLOAD

    def run(self, snapshot: Snapshot) -> list[Finding]:
        findings: list[Finding] = []
        # REVIEW.md R12: index events by (namespace, pod name) once per scan instead
        # of re-scanning the full event list per candidate pod (this check, unlike
        # its pod.pending.* siblings, doesn't pre-filter pods by phase first, so its
        # candidate set is every pod in the cluster).
        events_by_pod = index_events_by_pod(snapshot.cluster.events)
        reference_time = _newest_event_timestamp(snapshot.cluster.events)
        for pod in snapshot.cluster.pods:
            flagged_containers = [
                c for c in pod.containers if c.restart_count >= _RESTART_THRESHOLD
            ]
            if not flagged_containers:
                continue
            liveness_events = [
                event
                for event in events_by_pod.get((pod.namespace, pod.name), [])
                if _is_liveness_unhealthy_event(event, pod.name, pod.namespace)
                and _is_recent(event, reference_time)
            ]
            if not liveness_events:
                continue

            resource = ResourceRef(kind="Pod", namespace=pod.namespace, name=pod.name, uid=pod.uid)
            evidence: dict[str, object] = {
                "containers": [
                    {"name": c.name, "restart_count": c.restart_count} for c in flagged_containers
                ],
                "event_messages": [event.message for event in liveness_events],
                "event_count": sum(event.count for event in liveness_events),
            }
            findings.append(
                Finding(
                    id=Finding.make_id(CHECK_ID, resource),
                    check_id=CHECK_ID,
                    title=self.title,
                    severity=Severity.MEDIUM,
                    category=self.category,
                    resource=resource,
                    evidence=evidence,
                    probable_cause=(
                        "The pod's liveness probe keeps failing, causing the kubelet to "
                        "repeatedly restart the container(s)."
                    ),
                    remediation=(
                        "Check the probe definition (path/port/command, timeoutSeconds, "
                        "initialDelaySeconds) against what the application actually serves at "
                        "startup, and check application logs for the underlying cause of the "
                        "probe failure. `kubectl describe pod <pod>` shows recent probe events."
                    ),
                    docs_link=DOCS_LINK,
                    timestamp=datetime.now(UTC),
                )
            )
        return findings


check = PodProbesCheck()
