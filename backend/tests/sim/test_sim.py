"""Every situation alone, then random clusters that mix them. See README.md in this directory."""

from __future__ import annotations

import random

import pytest

from tests.sim.generate_cases import problem
from tests.sim.simulate import (
    CLUSTER_SITUATIONS,
    KNOWN_GAPS,
    load_cases,
    random_situations,
    run,
)
from tests.sim.situations import SITUATIONS

CASES = load_cases()
ALONE = [(name, 0) for name in CLUSTER_SITUATIONS] + [
    (name, number) for name, cases in CASES.items() for number in range(len(cases))
]


def test_every_pod_situation_has_cases() -> None:
    assert set(CASES) == set(SITUATIONS)
    wrong = {
        (name, number): reason
        for name, cases in CASES.items()
        for number, case in enumerate(cases)
        if (reason := problem(name, case))
    }
    assert not wrong


def test_known_gaps_name_real_situations() -> None:
    assert set(KNOWN_GAPS) <= set(CLUSTER_SITUATIONS) | set(SITUATIONS)


@pytest.mark.parametrize(("name", "number"), ALONE)
def test_situation_alone(name: str, number: int) -> None:
    cases = {name: [CASES[name][number]]} if name in CASES else {}
    result = run([name], seed=number, cases=cases)
    if name in KNOWN_GAPS:
        assert not result.right, f"{name} works now: remove it from KNOWN_GAPS"
    else:
        assert result.right, result


@pytest.mark.parametrize("seed", range(40))
def test_random_cluster(seed: int) -> None:
    names = [name for name in [*CLUSTER_SITUATIONS, *CASES] if name not in KNOWN_GAPS]
    result = run(random_situations(random.Random(seed), names), seed, CASES)
    assert result.right, result
