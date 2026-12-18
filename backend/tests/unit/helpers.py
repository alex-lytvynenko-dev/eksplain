"""Shared test helpers: load a ClusterSnapshot/AwsSnapshot fixture from
tests/fixtures/*.json."""

from __future__ import annotations

import json
from pathlib import Path

from kdiag.collectors.aws_snapshot import AwsSnapshot
from kdiag.collectors.k8s_snapshot import ClusterSnapshot

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures"


def load_cluster_snapshot(name: str) -> ClusterSnapshot:
    path = FIXTURES_DIR / f"{name}.json"
    data = json.loads(path.read_text())
    return ClusterSnapshot.model_validate(data)


def load_aws_snapshot(name: str) -> AwsSnapshot:
    """Phase 3b's EKS checks are the first to need an AwsSnapshot fixture (Phase
    2/3a checks are purely k8s-side)."""
    path = FIXTURES_DIR / f"{name}.json"
    data = json.loads(path.read_text())
    return AwsSnapshot.model_validate(data)
