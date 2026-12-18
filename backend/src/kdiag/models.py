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
# and for the health-score weighting (DECISIONS D13).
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

    @staticmethod
    def make_id(check_id: str, resource: ResourceRef) -> str:
        """Stable short hash of check_id + resource identity, so the same fault
        produces the same finding id across scans (used for de-dup / drill-down links)."""
        raw = f"{check_id}:{resource.kind}:{resource.namespace}:{resource.name}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
