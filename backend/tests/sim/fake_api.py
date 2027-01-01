"""Runs the real Kubernetes collector against raw API JSON held in memory.

`World` holds objects as the API server would return them (camelCase dicts). The official client
turns them into its own classes, so the collector sees the same objects as on a real cluster."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from kubernetes import client

from eksplain.collectors import k8s_collector
from eksplain.collectors.k8s_snapshot import ClusterSnapshot

Obj = dict[str, Any]
_API = client.ApiClient(client.Configuration())
_PAGE = 50  # smaller than the collector asks for, so that paging is used

_LISTS = {
    "list_node": "V1Node",
    "list_pod_for_all_namespaces": "V1Pod",
    "list_service_for_all_namespaces": "V1Service",
    "list_endpoints_for_all_namespaces": "V1Endpoints",
    "list_persistent_volume_claim_for_all_namespaces": "V1PersistentVolumeClaim",
    "list_storage_class": "V1StorageClass",
    "list_service_account_for_all_namespaces": "V1ServiceAccount",
    "list_deployment_for_all_namespaces": "V1Deployment",
    "list_daemon_set_for_all_namespaces": "V1DaemonSet",
    "list_stateful_set_for_all_namespaces": "V1StatefulSet",
    "list_event_for_all_namespaces": "CoreV1Event",
    "list_custom_resource_definition": "V1CustomResourceDefinition",
    "list_ingress_for_all_namespaces": "V1Ingress",
    "list_ingress_class": "V1IngressClass",
    "list_job_for_all_namespaces": "V1Job",
    "list_cron_job_for_all_namespaces": "V1CronJob",
    "list_horizontal_pod_autoscaler_for_all_namespaces": "V2HorizontalPodAutoscaler",
    "list_validating_webhook_configuration": "V1ValidatingWebhookConfiguration",
    "list_mutating_webhook_configuration": "V1MutatingWebhookConfiguration",
}


def ago(seconds: float) -> str:
    return (datetime.now(UTC) - timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")


def meta(name: str, namespace: str | None = None, age_s: float = 86400, **extra: Any) -> Obj:
    result: Obj = {"name": name, "uid": f"uid-{namespace}-{name}", "creationTimestamp": ago(age_s)}
    if namespace:
        result["namespace"] = namespace
    return result | extra


class World:
    def __init__(self) -> None:
        self.objects: dict[str, list[Obj]] = defaultdict(list)
        self.logs: dict[tuple[str, str, str], str] = {}
        self.aws_auth: Obj | None = None
        self.aws_auth_status = 404
        self.forbidden: set[str] = set()
        """Kinds that may not be listed."""

    def add(self, kind: str, obj: Obj) -> Obj:
        self.objects[kind].append(obj)
        return obj


class _FakeApi:
    def __init__(self, world: World) -> None:
        self._world = world

    def __getattr__(self, name: str) -> Any:
        kind = _LISTS[name]
        objects = self._world.objects[kind]

        def list_objects(limit: int, _continue: str | None = None) -> Any:
            if kind in self._world.forbidden:
                raise client.ApiException(status=403)
            start = int(_continue or 0)
            end = start + min(limit, _PAGE)
            page = json.dumps(objects[start:end])
            return SimpleNamespace(
                items=_API.deserialize(page, f"List[{kind}]", "application/json"),
                metadata=SimpleNamespace(_continue=str(end) if end < len(objects) else None),
            )

        return list_objects

    def read_namespaced_pod_log(self, name: str, namespace: str, container: str, **_: Any) -> str:
        log = self._world.logs.get((namespace, name, container))
        if log is None:
            raise client.ApiException(status=400)
        return log

    def read_namespaced_config_map(self, name: str, namespace: str) -> Any:
        if self._world.aws_auth is None:
            raise client.ApiException(status=self._world.aws_auth_status)
        return _API.deserialize(json.dumps(self._world.aws_auth), "V1ConfigMap", "application/json")

    def list_cluster_custom_object(self, **_: Any) -> Any:
        raise client.ApiException(status=403)  # what the Helm chart's permissions give

    def read_custom_resource_definition(self, name: str) -> Any:
        raise client.ApiException(status=404)

    def get_code(self) -> Any:
        return SimpleNamespace(git_version="v1.34.2-eks-0000000")


def collect(world: World) -> ClusterSnapshot:
    apis = (
        "CoreV1Api",
        "NetworkingV1Api",
        "BatchV1Api",
        "AutoscalingV2Api",
        "AdmissionregistrationV1Api",
        "AppsV1Api",
        "StorageV1Api",
        "ApiextensionsV1Api",
        "CustomObjectsApi",
        "VersionApi",
    )
    fake = SimpleNamespace(
        **{name: lambda: _FakeApi(world) for name in apis}, ApiException=client.ApiException
    )
    with (
        patch.object(k8s_collector, "client", fake),
        patch.object(k8s_collector, "_config_loaded", True),
    ):
        return k8s_collector.collect_cluster_snapshot()
