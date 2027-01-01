from __future__ import annotations

from eksplain import titles
from eksplain.checks.registry import CHECKS


def test_every_check_has_a_problem_title() -> None:
    assert {check.id for check in CHECKS} - titles._TITLES.keys() == set()
