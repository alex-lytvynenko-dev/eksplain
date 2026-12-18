"""pod.pending.scheduling — detects pods Pending due to taints/affinity/nodeSelector
(or any other scheduling constraint), as opposed to plain resource shortage.

Detection: pod `phase == "Pending"` AND a `Warning`/`FailedScheduling` event for that
pod whose message does NOT match `pod.pending.resources`'s "Insufficient cpu/memory"
pattern (imported directly from that module so the two checks never diverge — see
DECISIONS D16). Among the remaining (non-resource) events:
  - if any message matches a known taint/affinity/nodeSelector wording pattern, the
    finding's probable cause names that constraint;
  - otherwise the event still fires this check as an "unclassified scheduling
    failure" (DECISIONS D16) so a real failure is never silently dropped just
    because its wording doesn't match a known pattern.
"""

from __future__ import annotations

from datetime import UTC, datetime

from kdiag.checks.base import Snapshot, index_events_by_pod
from kdiag.checks.pod_pending_resources import _is_insufficient_resources_event
from kdiag.collectors.k8s_snapshot import EventInfo
from kdiag.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "pod.pending.scheduling"
DOCS_LINK = "docs/checks.md#podpendingscheduling"

_CONSTRAINT_MARKERS = (
    "didn't match pod's node affinity/selector",
    "didn't match pod affinity rules",
    "didn't match pod anti-affinity rules",
    "didn't match node selector",
    "had untolerated taint",
    "node(s) didn't match",
    "node(s) had taint",
)


def _is_failed_scheduling_event(event: EventInfo, pod_name: str, pod_namespace: str) -> bool:
    return (
        event.type == "Warning"
        and event.reason == "FailedScheduling"
        and event.involved_kind == "Pod"
        and event.involved_name == pod_name
        and event.namespace == pod_namespace
    )


def _matches_known_constraint(event: EventInfo) -> bool:
    message = event.message.lower()
    return any(marker in message for marker in _CONSTRAINT_MARKERS)


class PodPendingSchedulingCheck:
    id = CHECK_ID
    title = "Pod Pending — scheduling constraint"
    category = Category.SCHEDULING

    def run(self, snapshot: Snapshot) -> list[Finding]:
        findings: list[Finding] = []
        # REVIEW.md R12: index events by (namespace, pod name) once per scan instead
        # of re-scanning the full event list per candidate pod.
        events_by_pod = index_events_by_pod(snapshot.cluster.events)
        for pod in snapshot.cluster.pods:
            if pod.phase != "Pending":
                continue
            failed_scheduling_events = [
                event
                for event in events_by_pod.get((pod.namespace, pod.name), [])
                if _is_failed_scheduling_event(event, pod.name, pod.namespace)
            ]
            # Events matching the Insufficient cpu/memory pattern belong to the
            # sibling check (pod.pending.resources) — never double-fire on them here.
            non_resource_events = [
                event
                for event in failed_scheduling_events
                if not _is_insufficient_resources_event(event, pod.name, pod.namespace)
            ]
            if not non_resource_events:
                continue

            matched = [e for e in non_resource_events if _matches_known_constraint(e)]
            unclassified = [e for e in non_resource_events if e not in matched]

            resource = ResourceRef(kind="Pod", namespace=pod.namespace, name=pod.name, uid=pod.uid)
            evidence: dict[str, object] = {
                "event_messages": [event.message for event in non_resource_events],
                "event_count": sum(event.count for event in non_resource_events),
                "classified": bool(matched),
            }
            if matched:
                probable_cause = (
                    "The scheduler could not place the pod because no node satisfies its "
                    "taint toleration, node affinity/selector, or pod (anti-)affinity rules."
                )
            else:
                probable_cause = (
                    "The scheduler reported a FailedScheduling event for this pod that does "
                    "not match a known resource-shortage or taint/affinity wording pattern "
                    "(unclassified scheduling failure) — see the raw event message(s) in "
                    "evidence for the exact reason."
                )
                evidence["unclassified_event_messages"] = [e.message for e in unclassified]

            findings.append(
                Finding(
                    id=Finding.make_id(CHECK_ID, resource),
                    check_id=CHECK_ID,
                    title=self.title,
                    severity=Severity.MEDIUM,
                    category=self.category,
                    resource=resource,
                    evidence=evidence,
                    probable_cause=probable_cause,
                    remediation=(
                        "Run `kubectl describe pod <pod>` to see the exact scheduling "
                        "predicate that failed. Common fixes: add/adjust a toleration for the "
                        "node's taint, relax the pod's nodeSelector/affinity rules, or add "
                        "nodes matching the required labels."
                    ),
                    docs_link=DOCS_LINK,
                    timestamp=datetime.now(UTC),
                )
            )
        return findings


check = PodPendingSchedulingCheck()
