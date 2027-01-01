"""Shared test helpers: load a ClusterSnapshot/AwsSnapshot fixture from
tests/fixtures/*.json."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from eksplain.checks.base import Snapshot
from eksplain.collectors.aws_snapshot import AwsSnapshot
from eksplain.collectors.k8s_snapshot import ClusterSnapshot

NOW = datetime(2027, 1, 1, 12, 0, tzinfo=UTC)
FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures"


def load_cluster_snapshot(name: str) -> ClusterSnapshot:
    path = FIXTURES_DIR / f"{name}.json"
    data = json.loads(path.read_text())
    return ClusterSnapshot.model_validate(data)


def load_aws_snapshot(name: str) -> AwsSnapshot:
    """Load an AwsSnapshot fixture (only the EKS checks need one; the rest are
    purely k8s-side)."""
    path = FIXTURES_DIR / f"{name}.json"
    data = json.loads(path.read_text())
    return AwsSnapshot.model_validate(data)


def snapshot_of(**cluster: object) -> Snapshot:
    """A Snapshot with only the given objects, collected at NOW."""
    return Snapshot(
        cluster=ClusterSnapshot.model_validate(
            {"k8s_version": "v1.34.0", "collected_at": NOW} | cluster
        )
    )
