"""Check protocol and the Snapshot bundle checks run against.

Checks are pure functions over a `Snapshot` -> `list[Finding]`. They never call any
API directly (project architecture convention) — all data comes from the
collector-produced snapshots.
"""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel

from kdiag.collectors.aws_snapshot import AwsSnapshot
from kdiag.collectors.k8s_snapshot import ClusterSnapshot
from kdiag.models import Category, Finding


class Snapshot(BaseModel):
    cluster: ClusterSnapshot
    aws: AwsSnapshot | None = None


class Check(Protocol):
    id: str
    title: str
    category: Category

    def run(self, snapshot: Snapshot) -> list[Finding]: ...
