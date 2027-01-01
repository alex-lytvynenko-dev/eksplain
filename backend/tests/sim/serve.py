"""Serves the dashboard with a made-up cluster, to work on the screens and to test them.

Needs no cluster and no AWS. Build the frontend first. From backend/:
    .venv/bin/python -m tests.sim.serve --port 8000
`POST /sim/<scene>` switches to another scene and scans it. Scenes: see SCENES.
"""

from __future__ import annotations

import argparse
import random
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

import uvicorn
from fastapi import FastAPI, HTTPException

from eksplain import runner, titles
from eksplain.collectors.aws_snapshot import (
    AwsSnapshot,
    EksClusterInfo,
    SubnetInfo,
    VersionSupportInfo,
)
from eksplain.collectors.k8s_snapshot import ClusterSnapshot
from eksplain.config import settings
from tests.sim import simulate
from tests.sim.fake_api import collect, meta
from tests.sim.simulate import Sim, status_json

DIST = Path(__file__).parents[3] / "frontend" / "dist"


def _pod(sim: Sim, workload: str, namespace: str = "shop", **status: Any) -> str:
    """A pod of a Deployment that is not running well."""
    container = {
        "name": "app", "image": f"registry.example.com/{workload}:1.8.2", "ready": False,
        "restart_count": 0, "state": "waiting", "reason": "", "message": "",
    } | status  # fmt: skip
    digits = sim.rng.choices("bcdfghjklmnpqrstvwxz2456789", k=14)
    owner = f"{workload}-{''.join(digits[:9])}"
    return sim.pod(
        f"{owner}-{''.join(digits[9:])}",
        namespace,
        containers=[] if status.get("phase") == "Pending" else [status_json(container)],
        phase=status.get("phase", "Running"),
        node=None if status.get("phase") == "Pending" else "",
        owner=("ReplicaSet", owner),
        labels={"app": workload},
    )


def _base(nodes: int) -> Sim:
    """A healthy shop."""
    sim = Sim(random.Random(7))
    with patch.object(sim.rng, "randint", lambda low, high: 1 if (low, high) == (1, 6) else nodes):
        healthy = simulate.healthy_cluster(sim.rng)
    healthy.aws.cluster = EksClusterInfo(
        name="shop-prod",
        version="1.34",
        status="ACTIVE",
        arn="arn:aws:eks:eu-west-1:111122223333:cluster/shop-prod",
    )
    for name, namespace, replicas in (
        ("storefront", "shop", 4), ("cart", "shop", 3), ("catalog", "shop", 3),
        ("payments", "payments", 3), ("grafana", "monitoring", 1), ("prometheus", "monitoring", 2),
    ):  # fmt: skip
        healthy.workload(name, namespace, replicas=replicas)
        healthy.service(name, replicas, namespace)
    return healthy


def _faulty(nodes: int = 4, more: bool = False) -> Sim:
    sim = _base(nodes)
    back_off = {
        "state": "waiting", "reason": "CrashLoopBackOff", "message": "back-off 5m0s restarting",
        "last_reason": "Error", "last_exit_code": 1, "restart_count": 23,
    }  # fmt: skip
    for _ in range(3 if more else 1):
        crashed = _pod(sim, "checkout-api", **back_off)
        sim.world.logs[("shop", crashed, "app")] = (
            "INFO  starting checkout-api 1.8.2\n"
            "INFO  connecting to postgres at orders-db:5432\n"
            'FATAL password authentication failed for user "checkout"'
        )
    if more:
        _pod(sim, "recommender", **(back_off | {"last_reason": "OOMKilled", "last_exit_code": 137}))
    image = _pod(
        sim, "invoice-worker", "payments", reason="ImagePullBackOff",
        message='Back-off pulling image "registry.example.com/invoice-worker:1.8.2"',
    )  # fmt: skip
    sim.event(
        image, "payments",
        {"reason": "Failed", "type": "Warning", "minutes_ago": 2, "count": 40,
         "message": "Failed to pull image: manifest unknown: 1.8.2 not found"},
    )  # fmt: skip
    waiting = _pod(sim, "search-indexer", phase="Pending")
    sim.event(
        waiting, "shop",
        {"reason": "FailedScheduling", "type": "Warning", "minutes_ago": 1, "count": 12,
         "message": f"0/{nodes} nodes are available: {nodes} Insufficient memory."},
    )  # fmt: skip
    first = sim.world.objects["V1Node"][0]
    for condition in first["status"]["conditions"]:
        if condition["type"] == "DiskPressure":
            condition["status"] = "True"
    sim.service("orders-db", 0, "shop")
    for name in ("nightly-report", "thumbnailer", "mailer"):
        sim.workload(name, "jobs", replicas=1, resources=False)
    if more:
        role = "arn:aws:iam::111122223333:role/media-uploader"
        sim.aws.iam_roles[role] = simulate.IamRoleInfo(arn=role, exists=False)
        note = {"eks.amazonaws.com/role-arn": role}
        sim.world.add("V1ServiceAccount", {"metadata": meta("media", "shop", annotations=note)})
        sim.aws.subnets.append(
            SubnetInfo(
                subnet_id="subnet-0a41c2", cidr_block="10.0.3.0/24",
                availability_zone="eu-west-1b", available_ip_address_count=9,
            )
        )  # fmt: skip
    sim.aws.version_support = VersionSupportInfo(
        version_status="STANDARD_SUPPORT",
        end_of_standard_support=datetime.now(UTC).date() + timedelta(days=41),
        end_of_extended_support=date(2099, 1, 1),
    )
    sim.crd(("v1beta1", True), ("v1", False))
    return sim


SCENES = ("faulty", "large", "healthy", "no-aws", "unreadable", "slow")
scene = "faulty"
worlds = {"faulty": _faulty, "large": lambda: _faulty(30, more=True), "healthy": lambda: _base(3)}


def _collect_cluster() -> ClusterSnapshot:
    if scene == "unreadable":
        raise ConnectionError("GET https://10.100.0.1:443/api/v1/pods: connection timed out")
    return collect(worlds.get(scene, _faulty)().world)


def _collect_aws(_: list[str]) -> AwsSnapshot | None:
    return None if scene == "no-aws" else worlds.get(scene, _faulty)().aws


async def _past_scans() -> None:
    """A week of history, in which the faults came one after the other."""
    store = runner.store
    findings = sorted(store.findings, key=lambda f: f.id)
    # A fault of its own that was fixed during the week.
    gone = [
        f.model_copy(update={"id": "0" * 16, "problem": "pod.imagepull|shop|Deployment|mailer"})
        for f in findings
        if f.check_id == "pod.imagepull"
    ]
    late = "workload.noresources"  # appeared a few hours ago
    now = datetime.now(UTC)
    for hours in [*range(24 * 7, 0, -1), 0.1]:
        share = 1 - hours / (24 * 8)
        known = findings[: int(len(findings) * share)] + (gone if 10 < hours < 60 else [])
        known = [f for f in known if f.check_id != late]
        aws_skipped = 8 <= hours <= 10  # AWS did not answer for a while
        if aws_skipped:
            known = [f for f in known if not f.check_id.startswith("eks.")]
        store.history.record_scan(
            now - timedelta(hours=hours),
            known,
            lambda check_id, skipped=aws_skipped: skipped and check_id.startswith("eks."),
            aws_skipped=aws_skipped,
        )


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    await runner.store.run_scan()
    runner.store.history.close()
    runner.store._history = None
    await _past_scans()
    await runner.store.run_scan()
    yield


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    settings.db_path = ":memory:"
    settings.aws_enabled = True
    settings.eks_cluster_name = "shop-prod"
    settings.frontend_dist_path = str(DIST)
    runner.collect_cluster_snapshot = _collect_cluster  # type: ignore[attr-defined]
    runner.collect_aws_snapshot = _collect_aws  # type: ignore[attr-defined]

    from eksplain.main import app  # reads the settings above

    app.router.lifespan_context = _lifespan

    # A POST, because the dashboard takes every unknown GET. Before "/sim/{name}".
    @app.post("/sim/titles")
    async def problem_titles() -> list[str]:
        """The titles alerts would use, to compare with the screens'."""
        return [titles.title(problem) for problem in titles.group(runner.store.findings)]

    @app.post("/sim/{name}")
    async def switch(name: str) -> None:
        global scene
        if name not in SCENES:
            raise HTTPException(404)
        scene = name
        if name == "slow":  # the first scan has not finished
            runner.store.cluster_readable = None
            return
        await runner.store.run_scan()

    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
