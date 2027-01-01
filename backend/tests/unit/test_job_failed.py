from __future__ import annotations

from datetime import timedelta

from helpers import NOW, snapshot_of

from eksplain.checks.job_failed import check


def _job(name: str, outcome: str, age_h: int, cronjob: str | None = None) -> dict[str, object]:
    return {
        "name": name,
        "namespace": "shop",
        "cronjob": cronjob,
        "creation_timestamp": NOW - timedelta(hours=age_h),
        "conditions": [{"type": outcome, "status": "True", "reason": "BackoffLimitExceeded"}],
    }


def test_failed_job_detected_for_a_week() -> None:
    snapshot = snapshot_of(jobs=[_job("migrate", "Failed", 1), _job("old", "Failed", 200)])

    assert [f.resource.name for f in check.run(snapshot)] == ["migrate"]


def test_cronjob_is_judged_by_its_newest_finished_run() -> None:
    recovered = [_job("a-1", "Failed", 3, "a"), _job("a-2", "Complete", 2, "a")]
    broken = [_job("b-1", "Complete", 3, "b"), _job("b-2", "Failed", 2, "b")]
    [finding] = check.run(snapshot_of(jobs=recovered + broken))

    assert (finding.resource.kind, finding.resource.name) == ("CronJob", "b")


def test_suspended_cronjob_not_flagged() -> None:
    snapshot = snapshot_of(
        jobs=[_job("b-1", "Failed", 2, "b")],
        cronjobs=[{"name": "b", "namespace": "shop", "suspended": True}],
    )

    assert check.run(snapshot) == []
