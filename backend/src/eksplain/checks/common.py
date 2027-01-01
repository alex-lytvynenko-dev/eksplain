"""The one way the newer checks build a finding."""

from __future__ import annotations

from datetime import UTC, datetime

from eksplain.models import Category, Finding, ResourceRef, Severity


def finding(
    check_id: str,
    title: str,
    category: Category,
    severity: Severity,
    resource: ResourceRef,
    evidence: dict[str, object],
    cause: str,
    remediation: str,
) -> Finding:
    return Finding(
        id=Finding.make_id(check_id, resource),
        check_id=check_id,
        title=title,
        severity=severity,
        category=category,
        resource=resource,
        evidence=evidence,
        probable_cause=cause,
        remediation=remediation,
        docs_link=f"docs/checks.md#{check_id.replace('.', '')}",
        timestamp=datetime.now(UTC),
    )
