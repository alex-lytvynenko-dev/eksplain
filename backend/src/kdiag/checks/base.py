"""Check protocol and the Snapshot bundle checks run against.

Checks are pure functions over a `Snapshot` -> `list[Finding]`. They never call any
API directly (project architecture convention) — all data comes from the
collector-produced snapshots.
"""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel

from kdiag.collectors.aws_snapshot import AwsSnapshot
from kdiag.collectors.k8s_snapshot import ClusterSnapshot, EventInfo
from kdiag.models import Category, Finding


class Snapshot(BaseModel):
    cluster: ClusterSnapshot
    aws: AwsSnapshot | None = None


class Check(Protocol):
    id: str
    title: str
    category: Category

    def run(self, snapshot: Snapshot) -> list[Finding]: ...


def index_events_by_pod(events: list[EventInfo]) -> dict[tuple[str, str], list[EventInfo]]:
    """Group events by `(namespace, involved_name)` for `involved_kind == "Pod"`
    events, built once per scan.

    REVIEW.md R12: `pod.pending.resources`, `pod.pending.scheduling`, and
    `pod.probes` each used to re-scan the *entire* event list once per candidate
    pod (O(candidate_pods x total_events)). Building this index once turns each
    check's per-pod lookup into an O(1) dict access, so the combined cost is
    O(pods + events) instead. Non-Pod events (e.g. against a Node or Deployment)
    are dropped here since none of the three callers need them."""
    index: dict[tuple[str, str], list[EventInfo]] = {}
    for event in events:
        if event.involved_kind != "Pod":
            continue
        index.setdefault((event.namespace, event.involved_name), []).append(event)
    return index
