"""Core shared data model: Severity, Category, ResourceRef, Finding.

This module is covered by mypy strict mode (see pyproject.toml) — it is one of the
"core modules" of the backend.
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class Severity(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


# Ordering from most to least severe, used for e2e "at least this severe" assertions
# and for the health-score weighting.
SEVERITY_ORDER: list[Severity] = [
    Severity.CRITICAL,
    Severity.HIGH,
    Severity.MEDIUM,
    Severity.LOW,
    Severity.INFO,
]


class Category(StrEnum):
    WORKLOAD = "workload"
    SCHEDULING = "scheduling"
    STORAGE = "storage"
    NETWORKING = "networking"
    NODE = "node"
    EKS_CONTROL_PLANE = "eks_control_plane"
    EKS_NETWORKING = "eks_networking"
    EKS_AUTH = "eks_auth"
    EKS_ADDONS = "eks_addons"


class ResourceRef(BaseModel):
    kind: str
    namespace: str | None = None
    name: str
    uid: str | None = None


class Finding(BaseModel):
    id: str
    check_id: str
    title: str
    severity: Severity
    category: Category
    resource: ResourceRef
    evidence: dict[str, Any] = Field(default_factory=dict)
    probable_cause: str
    remediation: str
    docs_link: str
    timestamp: datetime
    problem: str | None = None
    """What there is to fix: findings that share it are one problem (see problems.py)."""

    @property
    def problem_key(self) -> str:
        return self.problem or self.id

    @staticmethod
    def make_id(check_id: str, resource: ResourceRef) -> str:
        """Stable short hash of check_id + resource identity, so the same fault
        produces the same finding id across scans (used for de-dup / drill-down links)."""
        raw = f"{check_id}:{resource.kind}:{resource.namespace}:{resource.name}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


class MuteScope(StrEnum):
    FINDING = "finding"
    NAMESPACE = "namespace"
    """This check on any resource in the finding's namespace."""
    CHECK = "check"
    """This check everywhere."""


class Mute(BaseModel):
    id: str
    scope: MuteScope
    check_id: str
    namespace: str | None = None
    finding_id: str | None = None
    title: str
    reason: str | None = None
    created_at: datetime
    expires_at: datetime | None = None

    def matches(self, finding: Finding) -> bool:
        if self.scope == MuteScope.FINDING:
            return finding.id == self.finding_id
        if finding.check_id != self.check_id:
            return False
        return self.scope == MuteScope.CHECK or finding.resource.namespace == self.namespace


class FindingView(Finding):
    """A finding as the API returns it: the check's result plus its history."""

    first_seen: datetime
    resolved_at: datetime | None = None
    mute: Mute | None = None


SCORE_WEIGHTS = {Severity.CRITICAL: 25, Severity.HIGH: 10, Severity.MEDIUM: 3, Severity.LOW: 1}
SCORE_HALF = 75
"""The penalty at which the score is 50."""


def health_score(findings: list[Finding]) -> int:
    """100 * 75 / (75 + penalty). The penalty adds up each problem once, with its worst
    finding: critical 25, high 10, medium 3, low 1, info 0. The curve never reaches 0, so
    fixing a problem raises the score on a badly broken cluster too."""
    problems: dict[str, int] = {}
    for f in findings:
        key = f.problem_key
        problems[key] = max(problems.get(key, 0), SCORE_WEIGHTS.get(f.severity, 0))
    return round(100 * SCORE_HALF / (SCORE_HALF + sum(problems.values())))
