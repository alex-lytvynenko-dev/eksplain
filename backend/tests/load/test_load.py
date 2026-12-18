"""Synthetic load test (SPEC Phase 6 requirement, REVIEW.md section 5 "Memory on
1000+ pods"): generates a 1000+ pod `ClusterSnapshot` with a realistic, non-sparse
event list and asserts the full 19-check runner (`for check in CHECKS:
check.run(snapshot)`, same iteration pattern `runner.py::_execute` uses) completes
within a generous but meaningful time budget.

Event-list realism (REVIEW.md R12's own recommendation, see `generate_snapshot.py`):
~10% of pods are Pending/restarting with 2-5 correlated events each, plus baseline
Scheduled+Pulled events for every healthy pod -- specifically so this test would
actually fail if `pod.pending.resources`/`pod.pending.scheduling`/`pod.probes`
regressed back to an unindexed O(candidate_pods x total_events) scan, rather than
passing trivially against a sparse, unrepresentative event list.

Time budget (3 seconds): chosen as "generous but meaningful", not a tight perf SLA.
With the R12 event-index fix in place, ~1200 pods x ~2700 events x 19 checks runs
well under 1 second in-process on ordinary dev/CI hardware (no I/O, pure in-memory
Pydantic model traversal) -- 3s leaves roughly 5-10x headroom for slower CI
machines while still being tight enough that a reintroduced O(pods x events) nested
scan (which would push this well into the tens of seconds at this pod/event count)
fails loudly and immediately, which is this test's actual purpose: catching a
regression, not certifying a specific throughput number.

Wiring choice: this file lives under `backend/tests/load/`, inside pytest's
configured `testpaths = ["tests"]` (`backend/pyproject.toml`), so it runs
automatically as part of `make test` / `uv run pytest` rather than needing a
separate `make load-test` target. At well under 1 second added to the suite, a
second invocation path to opt in/out wasn't judged worth the extra Makefile
surface.
"""

from __future__ import annotations

import time

from generate_snapshot import generate_synthetic_cluster_snapshot

from kdiag.checks.base import Snapshot
from kdiag.checks.registry import CHECKS

_TIME_BUDGET_S = 3.0
_MIN_POD_COUNT = 1000
_MIN_EVENT_COUNT = 2000


def test_check_runner_completes_within_budget_on_1000plus_pods() -> None:
    cluster = generate_synthetic_cluster_snapshot(pod_count=1200)

    # Sanity-check the fixture itself is actually the scale this test claims to
    # exercise -- a generator bug silently shrinking pod/event counts would make
    # this test pass for the wrong reason (REVIEW.md R12's "sparse event list"
    # warning applies just as much to a broken generator as a hand-written one).
    assert len(cluster.pods) >= _MIN_POD_COUNT
    assert len(cluster.events) >= _MIN_EVENT_COUNT

    snapshot = Snapshot(cluster=cluster)

    started = time.monotonic()
    findings = []
    for check in CHECKS:
        findings.extend(check.run(snapshot))
    elapsed = time.monotonic() - started

    assert elapsed < _TIME_BUDGET_S, (
        f"check runner took {elapsed:.2f}s for {len(cluster.pods)} pods / "
        f"{len(cluster.events)} events (budget {_TIME_BUDGET_S}s) -- likely an "
        "O(candidate_pods x total_events) regression in one of the per-pod "
        "event-correlation checks (REVIEW.md R12)"
    )

    # The generated abnormal pods (~10% of pod_count) should actually be caught,
    # not silently dropped -- an empty result here would mean the generator and
    # the checks have drifted apart, which would make the timing assertion above
    # meaningless (nothing would be doing real correlation work).
    assert len(findings) > 0
    check_ids_fired = {f.check_id for f in findings}
    assert "pod.pending.resources" in check_ids_fired
    assert "pod.pending.scheduling" in check_ids_fired
    assert "pod.probes" in check_ids_fired
