#!/usr/bin/env python3
"""Scenario verification e2e script.

Reads every `scenarios/<check_id>/expected.json`, triggers a scan against a
*running* eksplain backend (`POST /api/scan`), polls `GET /api/scan/status` until it
finishes, then asserts each `expected.json` is matched by at least one finding from
`GET /api/findings` with the expected `check_id`/`resource` and a severity at least
as severe as `min_severity`.

Assumes someone already applied the scenario manifests (`make scenarios` /
`deploy/scenarios_apply.sh apply`) AND that a eksplain backend process is already
running and reachable (default `http://localhost:8000`, override with
`EKSPLAIN_API_BASE_URL`) pointed at the same cluster. This script does **not** start
the backend itself — see `deploy/verify_backend.sh`, which does both in order.

Some faults (CrashLoopBackOff, OOMKilled) take the kubelet some wall-clock time to
manifest after a manifest is first applied, so this retries the scan a bounded
number of times rather than asserting after a single scan.

Exit code: 0 if every expectation was matched, 1 otherwise (with a clear listing of
what was not matched).

Run with `uv run python ../tests/e2e/check_scenarios.py` from `backend/` (uses
backend's `httpx` dev dependency), or any Python 3.12+ interpreter with `httpx`
installed.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parents[2]
SCENARIOS_DIR = REPO_ROOT / "scenarios"
# Limits the run to one scenarios/<id>/ directory (see deploy/verify_scenario.sh).
ONLY_SCENARIO = os.environ.get("EKSPLAIN_E2E_SCENARIO", "")
BASE_URL = os.environ.get("EKSPLAIN_API_BASE_URL", "http://localhost:8000")

# Most severe first — matches eksplain.models.SEVERITY_ORDER, duplicated here rather
# than imported so this script can run standalone without the eksplain package on the
# path.
_SEVERITY_ORDER = ["critical", "high", "medium", "low", "info"]


def _severity_rank(severity: str) -> int:
    try:
        return _SEVERITY_ORDER.index(severity)
    except ValueError:
        return len(_SEVERITY_ORDER)


def _is_severe_enough(actual: str, minimum: str) -> bool:
    return _severity_rank(actual) <= _severity_rank(minimum)


def _load_expectations() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Returns (check_expectations, clean_baseline_entries).

    Most `scenarios/*/expected.json` name a `check_id` + `resource` to match against
    a finding (see `_matches`). `scenarios/_clean_baseline/` is special: it has no
    corresponding check_id (it's the false-positive guard), so its
    expected.json instead carries `{"clean_baseline": true, "namespace": "..."}` and
    is asserted differently (see `_clean_baseline_violations`) — this loader routes
    it to a separate list rather than the normal per-check matching loop. Likewise,
    a check with no scenario directory at all (e.g. `node.notready`,
    unit-fixture-only, no live scenario) simply never appears here; nothing assumes
    every check_id under `backend/src/eksplain/checks/` has a matching scenario dir.
    """
    expectations: list[dict[str, Any]] = []
    baseline_entries: list[dict[str, Any]] = []
    for expected_path in sorted(SCENARIOS_DIR.glob("*/expected.json")):
        if ONLY_SCENARIO and expected_path.parent.name != ONLY_SCENARIO:
            continue
        data = json.loads(expected_path.read_text())
        data["_scenario"] = expected_path.parent.name
        if data.get("clean_baseline"):
            baseline_entries.append(data)
        else:
            expectations.append(data)
    if not expectations and not baseline_entries:
        print(f"no scenarios/*/expected.json found under {SCENARIOS_DIR}", file=sys.stderr)
        sys.exit(1)
    return expectations, baseline_entries


def _trigger_scan(client: httpx.Client) -> str:
    resp = client.post(f"{BASE_URL}/api/scan")
    resp.raise_for_status()
    scan_id: str = resp.json()["scan_id"]
    return scan_id


def _wait_for_scan(client: httpx.Client, scan_id: str, timeout_s: float = 60.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        resp = client.get(f"{BASE_URL}/api/scan/status")
        resp.raise_for_status()
        status = resp.json()
        if status["state"] == "idle" and status.get("scan_id") == scan_id:
            return
        time.sleep(1.0)
    raise TimeoutError(f"scan {scan_id} did not finish within {timeout_s}s")


def _fetch_findings(client: httpx.Client) -> list[dict[str, Any]]:
    resp = client.get(f"{BASE_URL}/api/findings", params={"limit": 1000})
    resp.raise_for_status()
    items: list[dict[str, Any]] = resp.json()["items"]
    return items


def _matches(finding: dict[str, Any], expectation: dict[str, Any]) -> bool:
    if finding["check_id"] != expectation["check_id"]:
        return False
    expected_resource = expectation["resource"]
    actual_resource = finding["resource"]
    for key in ("kind", "namespace", "name"):
        expected_value = expected_resource.get(key)
        if expected_value is None:
            # Wildcard: omitted (or explicitly null) in expected.json. Used for
            # resource identities that aren't known ahead of time — e.g.
            # eks.nodegroup's live scenario fires on the k3s node's own (dynamic)
            # hostname, and eks.cni.ip_exhaustion's subnet signal fires on a
            # moto-generated (non-deterministic) subnet_id. Safe because `check_id`
            # is already asserted above, scoping the wildcard to one check's
            # findings for this one scan.
            continue
        if actual_resource.get(key) != expected_value:
            return False
    return _is_severe_enough(finding["severity"], expectation["min_severity"])


def _clean_baseline_violations(
    findings: list[dict[str, Any]], baseline_entries: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """False-positive guard: no `critical` or `high` severity
    finding may reference a resource inside any clean-baseline namespace."""
    baseline_namespaces = {entry["namespace"] for entry in baseline_entries}
    violations = []
    for finding in findings:
        if finding.get("severity") not in ("critical", "high"):
            continue
        if finding.get("resource", {}).get("namespace") in baseline_namespaces:
            violations.append(finding)
    return violations


def main() -> int:
    expectations, baseline_entries = _load_expectations()
    # CrashLoopBackOff in particular needs several restarts before the kubelet
    # reports that reason, and the per-restart backoff grows exponentially
    # (10s/20s/40s/80s/160s/...) with each *waiting* window only as wide as the
    # current backoff step — a short poll interval can miss the early, narrow
    # windows entirely. Defaults give ~5 minutes of total budget, comfortably
    # covering the 40s/80s/160s windows observed in practice against the VM.
    max_attempts = int(os.environ.get("EKSPLAIN_E2E_MAX_ATTEMPTS", "15"))
    retry_sleep_s = float(os.environ.get("EKSPLAIN_E2E_RETRY_SLEEP_S", "20"))

    unmatched: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    with httpx.Client(timeout=30.0) as client:
        for attempt in range(1, max_attempts + 1):
            print(f"[check_scenarios] attempt {attempt}/{max_attempts}: triggering scan")
            scan_id = _trigger_scan(client)
            _wait_for_scan(client, scan_id)
            findings = _fetch_findings(client)

            unmatched = [
                exp for exp in expectations if not any(_matches(f, exp) for f in findings)
            ]
            if not unmatched:
                print(f"[check_scenarios] all {len(expectations)} expected finding(s) matched")
                break

            print(
                f"[check_scenarios] {len(unmatched)}/{len(expectations)} expectation(s) not "
                "yet matched: " + ", ".join(f"{e['_scenario']} ({e['check_id']})" for e in unmatched)
            )
            if attempt < max_attempts:
                time.sleep(retry_sleep_s)

    if unmatched:
        print(
            "\n[check_scenarios] FAILED — the following expected findings were never matched:",
            file=sys.stderr,
        )
        for exp in unmatched:
            print(
                f"  - scenario={exp['_scenario']} check_id={exp['check_id']} "
                f"resource={exp['resource']} min_severity={exp['min_severity']}",
                file=sys.stderr,
            )
        return 1

    if baseline_entries:
        violations = _clean_baseline_violations(findings, baseline_entries)
        if violations:
            print(
                "\n[check_scenarios] FAILED — critical/high finding(s) in the clean "
                "baseline namespace (false positive):",
                file=sys.stderr,
            )
            for finding in violations:
                print(
                    f"  - check_id={finding['check_id']} resource={finding['resource']} "
                    f"severity={finding['severity']}",
                    file=sys.stderr,
                )
            return 1
        print(
            f"[check_scenarios] clean baseline guard passed "
            f"({len(baseline_entries)} baseline namespace(s), no critical/high findings)"
        )

    return 0


if __name__ == "__main__":
    sys.exit(main())
