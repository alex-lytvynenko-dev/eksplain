"""The collector reads API JSON through the official client, as on a real cluster."""

from __future__ import annotations

import pytest
from kubernetes import client

from eksplain.checks.base import Snapshot
from eksplain.checks.registry import CHECKS
from eksplain.runner import unreadable_checks
from tests.sim.fake_api import World, collect, meta


def _world() -> World:
    world = World()
    failed = {"type": "Failed", "status": "True", "reason": "BackoffLimitExceeded"}
    selector = {"matchLabels": {"app": "a"}}
    template = {"spec": {"containers": [{"name": "a", "image": "a:1"}]}}
    backend = {"service": {"name": "gone", "port": {"name": "http"}}}
    world.add("V1Ingress", {"metadata": meta("web", "shop"), "spec": {"defaultBackend": backend}})
    world.add("V1IngressClass", {"metadata": meta("nginx"), "spec": {"controller": "x/nginx"}})
    world.add(
        "V1Job",
        {
            "metadata": meta("migrate", "shop"),
            "spec": {"selector": selector, "template": template},
            "status": {"conditions": [failed]},
        },
    )
    world.add(
        "V1CronJob",
        {
            "metadata": meta("report", "shop"),
            "spec": {"schedule": "@daily", "jobTemplate": {"spec": {"template": template}}},
        },
    )
    world.add(
        "V2HorizontalPodAutoscaler",
        {
            "metadata": meta("web", "shop"),
            "spec": {
                "maxReplicas": 3,
                "scaleTargetRef": {"kind": "Deployment", "name": "gone"},
            },
            "status": {
                "desiredReplicas": 0,
                "conditions": [
                    {"type": "AbleToScale", "status": "False", "reason": "FailedGetScale"}
                ],
            },
        },
    )
    world.add(
        "V1ValidatingWebhookConfiguration",
        {
            "metadata": meta("policy"),
            "webhooks": [
                {
                    "name": "policy.example.com",
                    "sideEffects": "None",
                    "admissionReviewVersions": ["v1"],
                    "clientConfig": {"service": {"namespace": "shop", "name": "gone"}},
                    "rules": [{"resources": ["pods"]}],
                }
            ],
        },
    )
    return world


def test_new_kinds_reach_their_checks() -> None:
    snapshot = Snapshot(cluster=collect(_world()))
    found = {f.check_id for check in CHECKS for f in check.run(snapshot)}

    assert {"ingress.broken", "job.failed", "hpa.unhealthy", "webhook.unavailable"} <= found


@pytest.mark.parametrize(
    ("api", "method"),
    [
        (client.NetworkingV1Api, "list_ingress_for_all_namespaces"),
        (client.NetworkingV1Api, "list_ingress_class"),
        (client.BatchV1Api, "list_job_for_all_namespaces"),
        (client.BatchV1Api, "list_cron_job_for_all_namespaces"),
        (client.AutoscalingV2Api, "list_horizontal_pod_autoscaler_for_all_namespaces"),
        (client.AdmissionregistrationV1Api, "list_validating_webhook_configuration"),
        (client.AdmissionregistrationV1Api, "list_mutating_webhook_configuration"),
    ],
)
def test_client_has_the_calls(api: type, method: str) -> None:
    assert hasattr(api, method)


def test_a_kind_that_may_not_be_listed_skips_its_check() -> None:
    world = _world()
    world.forbidden = {"V1Job"}
    cluster = collect(world)

    assert cluster.jobs is None
    assert unreadable_checks(cluster) == {"job.failed"}
