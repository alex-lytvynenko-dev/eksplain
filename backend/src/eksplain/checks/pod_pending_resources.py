"""pod.pending.resources — detects pods Pending due to insufficient CPU/memory.

Detection: a Pending pod without a node that has a `FailedScheduling` Warning event
saying "Insufficient <resource>" (CPU, memory, GPU, ...) or "Too many pods". Other
scheduling failures belong to `pod.pending.scheduling`.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

from eksplain.checks.base import Snapshot, index_events_by_pod
from eksplain.collectors.k8s_snapshot import EventInfo
from eksplain.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "pod.pending.resources"
DOCS_LINK = "docs/checks.md#podpendingresources"
# "Insufficient cpu", "Insufficient nvidia.com/gpu", or "Too many pods".
_SHORT_OF = re.compile(r"insufficient ([\w./-]*[\w])|too many (pods)", re.IGNORECASE)


def _is_insufficient_resources_event(event: EventInfo, pod_name: str, pod_namespace: str) -> bool:
    return (
        event.type == "Warning"
        and event.reason == "FailedScheduling"
        and event.involved_kind == "Pod"
        and event.involved_name == pod_name
        and event.namespace == pod_namespace
        and _SHORT_OF.search(event.message) is not None
    )


class PodPendingResourcesCheck:
    id = CHECK_ID
    title = "Pod Pending — no node has room for it"
    category = Category.SCHEDULING

    def run(self, snapshot: Snapshot) -> list[Finding]:
        findings: list[Finding] = []
        # index events by (namespace, pod name) once per scan instead
        # of re-scanning the full event list per candidate pod.
        events_by_pod = index_events_by_pod(snapshot.cluster.events)
        for pod in snapshot.cluster.pods:
            # A pod that has a node was placed: its scheduling events are history.
            if pod.phase != "Pending" or pod.node_name:
                continue
            matching_events = [
                event
                for event in events_by_pod.get((pod.namespace, pod.name), [])
                if _is_insufficient_resources_event(event, pod.name, pod.namespace)
            ]
            if not matching_events:
                continue
            resource = ResourceRef(kind="Pod", namespace=pod.namespace, name=pod.name, uid=pod.uid)
            short_of = sorted(
                {
                    (m[1] or m[2]).lower()
                    for event in matching_events
                    for m in _SHORT_OF.finditer(event.message)
                }
            )
            evidence: dict[str, object] = {
                "short_of": short_of,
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
                        "The scheduler could not place the pod because no node has enough "
                        f"of what it needs free ({', '.join(short_of)})."
                    ),
                    remediation=(
                        "Add nodes, lower the pod's requests, or free capacity on the nodes "
                        "that exist. Run `kubectl describe pod <pod>` to see the exact amount "
                        "that was short."
                    ),
                    docs_link=DOCS_LINK,
                    timestamp=datetime.now(UTC),
                )
            )
        return findings


check = PodPendingResourcesCheck()
