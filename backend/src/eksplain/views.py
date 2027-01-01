"""Joins the current findings with their history and the mute rules."""

from __future__ import annotations

from eksplain.history import History, Record
from eksplain.models import SEVERITY_ORDER, Finding, FindingView, Mute


def view(finding: Finding, record: Record | None, mutes: list[Mute]) -> FindingView:
    return FindingView(
        **dict(finding),
        first_seen=record.first_seen if record else finding.timestamp,
        resolved_at=record.resolved_at if record else None,
        mute=next((m for m in mutes if m.matches(finding)), None),
    )


def current_views(history: History, findings: list[Finding]) -> list[FindingView]:
    """The latest scan's findings, worst first and then newest first."""
    records = history.records([f.id for f in findings])
    mutes = history.mutes()
    views = []
    for finding in findings:
        record = records.get(finding.id)
        # The latest scan found it, so a stored "resolved" is out of date (the scan
        # could not be recorded): show it as open and new.
        if record is not None and record.resolved_at is not None:
            record = None
        views.append(view(finding, record, mutes))
    views.sort(key=lambda v: (v.title, v.resource.namespace or "", v.resource.name))
    views.sort(key=lambda v: v.first_seen, reverse=True)
    views.sort(key=lambda v: SEVERITY_ORDER.index(v.severity))
    return views
