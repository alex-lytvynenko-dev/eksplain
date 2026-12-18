"""pod.pending.resources — detects pods Pending due to insufficient CPU/memory.

Detection: pod `phase == "Pending"` AND a `FailedScheduling` Warning event (for that
pod) whose message contains "Insufficient cpu" or "Insufficient memory"
(case-insensitive substring match). Phase 3 adds the taint/affinity sibling check
(`pod.pending.scheduling`) and the "unclassified scheduling failure" fallback for
`FailedScheduling` messages matching neither known pattern (DECISIONS D16) — not in
scope here.
"""

from __future__ import annotations

from datetime import UTC, datetime

from kdiag.checks.base import Snapshot, index_events_by_pod
from kdiag.collectors.k8s_snapshot import EventInfo
from kdiag.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "pod.pending.resources"
DOCS_LINK = "docs/checks.md#podpendingresources"
_INSUFFICIENT_MARKERS = ("insufficient cpu", "insufficient memory")


def _is_insufficient_resources_event(event: EventInfo, pod_name: str, pod_namespace: str) -> bool:
    return (
        event.type == "Warning"
        and event.reason == "FailedScheduling"
        and event.involved_kind == "Pod"
        and event.involved_name == pod_name
        and event.namespace == pod_namespace
        and any(marker in event.message.lower() for marker in _INSUFFICIENT_MARKERS)
    )


class PodPendingResourcesCheck:
    id = CHECK_ID
    title = "Pod Pending — insufficient CPU/memory"
    category = Category.SCHEDULING

    def run(self, snapshot: Snapshot) -> list[Finding]:
        findings: list[Finding] = []
        # REVIEW.md R12: index events by (namespace, pod name) once per scan instead
        # of re-scanning the full event list per candidate pod.
        events_by_pod = index_events_by_pod(snapshot.cluster.events)
        for pod in snapshot.cluster.pods:
            if pod.phase != "Pending":
                continue
            matching_events = [
                event
                for event in events_by_pod.get((pod.namespace, pod.name), [])
                if _is_insufficient_resources_event(event, pod.name, pod.namespace)
            ]
            if not matching_events:
                continue
            resource = ResourceRef(kind="Pod", namespace=pod.namespace, name=pod.name, uid=pod.uid)
            evidence: dict[str, object] = {
                "event_messages": [event.message for event in matching_events],
                "event_count": sum(event.count for event in matching_events),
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
                        "The scheduler could not place the pod because no node currently has "
                        "enough free CPU or memory to satisfy its resource requests."
                    ),
                    remediation=(
                        "Scale the cluster/nodegroup, reduce the pod's resource requests, or free "
                        "capacity on existing nodes. Run `kubectl describe pod <pod>` to see the "
                        "exact resource and amount that was short."
                    ),
                    docs_link=DOCS_LINK,
                    timestamp=datetime.now(UTC),
                )
            )
        return findings


check = PodPendingResourcesCheck()
