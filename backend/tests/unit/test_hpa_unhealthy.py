from __future__ import annotations

from datetime import timedelta

import pytest
from helpers import NOW, snapshot_of

from eksplain.checks.hpa_unhealthy import check
from eksplain.models import Severity


def _hpa(type_: str, status: str, reason: str, age_min: int = 60) -> dict[str, object]:
    return {
        "name": "web",
        "namespace": "shop",
        "target_kind": "Deployment",
        "target_name": "web",
        "max_replicas": 5,
        "current_replicas": 5,
        "creation_timestamp": NOW - timedelta(minutes=age_min),
        "conditions": [{"type": type_, "status": status, "reason": reason}],
    }


@pytest.mark.parametrize(
    ("condition", "severity"),
    [
        (("AbleToScale", "False", "FailedGetScale"), Severity.MEDIUM),
        (("ScalingActive", "False", "FailedGetResourceMetric"), Severity.MEDIUM),
        (("ScalingLimited", "True", "TooManyReplicas"), Severity.LOW),
    ],
)
def test_problem_detected(condition: tuple[str, str, str], severity: Severity) -> None:
    [finding] = check.run(snapshot_of(hpas=[_hpa(*condition)]))

    assert finding.severity == severity


@pytest.mark.parametrize(
    "hpa",
    [
        _hpa("ScalingActive", "False", "ScalingDisabled"),
        _hpa("ScalingActive", "False", "FailedGetResourceMetric", age_min=1),
        _hpa("ScalingLimited", "True", "TooFewReplicas"),
        _hpa("ScalingActive", "True", "ValidMetricFound"),
    ],
)
def test_normal_state_not_flagged(hpa: dict[str, object]) -> None:
    assert check.run(snapshot_of(hpas=[hpa])) == []
