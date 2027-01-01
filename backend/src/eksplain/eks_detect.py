"""Take the EKS cluster name and region from the kubeconfig, so that a local run against
EKS needs no AWS settings of its own.

`aws eks update-kubeconfig` writes a user entry that runs `aws eks get-token
--cluster-name <name> --region <region>`. When the current context uses it, and nothing
about AWS is configured, eksplain describes that same cluster.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import structlog
import yaml

from eksplain.config import Settings

logger = structlog.get_logger(__name__)


def _load_kubeconfigs() -> list[dict[str, Any]]:
    paths = os.environ.get("KUBECONFIG") or str(Path.home() / ".kube" / "config")
    documents = []
    for path in paths.split(os.pathsep):
        try:
            document = yaml.safe_load(Path(path).expanduser().read_text())
        except (OSError, UnicodeDecodeError, yaml.YAMLError):
            continue
        if isinstance(document, dict):
            documents.append(document)
    return documents


def _named(documents: list[dict[str, Any]], section: str, name: str, key: str) -> dict[str, Any]:
    for document in documents:
        for entry in document.get(section) or []:
            if entry.get("name") == name:
                return entry.get(key) or {}
    return {}


def _option(args: list[str], name: str) -> str | None:
    for index, arg in enumerate(args):
        if arg == name and index + 1 < len(args):
            return args[index + 1]
        if arg.startswith(f"{name}="):
            return arg.split("=", 1)[1]
    return None


def _current_eks_user() -> tuple[str, str | None, str | None] | None:
    """(cluster name, region, AWS profile) of the current context, if it is an EKS one."""
    documents = _load_kubeconfigs()
    current = next((d["current-context"] for d in documents if d.get("current-context")), None)
    if not current:
        return None
    user_name = _named(documents, "contexts", current, "context").get("user", "")
    plugin = _named(documents, "users", user_name, "user").get("exec") or {}
    args = [str(arg) for arg in plugin.get("args") or []]
    if "get-token" not in args:
        return None
    cluster = _option(args, "--cluster-name")
    if not cluster:
        return None
    env = {item.get("name"): item.get("value") for item in plugin.get("env") or []}
    region = _option(args, "--region") or env.get("AWS_REGION") or env.get("AWS_DEFAULT_REGION")
    return cluster, region, _option(args, "--profile") or env.get("AWS_PROFILE")


def apply_eks_defaults(settings: Settings) -> None:
    """Fill in the AWS settings from the kubeconfig. Anything set explicitly wins, and
    an explicit endpoint or EKSPLAIN_AWS_ENABLED=false turns detection off."""
    if settings.aws_enabled is False or settings.aws_endpoint is not None:
        return
    try:
        found = _current_eks_user()
    except (AttributeError, KeyError, TypeError):
        logger.warning("kubeconfig_eks_detection_failed", exc_info=True)
        return
    if found is None:
        return
    cluster, region, profile = found
    given = settings.model_fields_set
    if "eks_cluster_name" in given and settings.eks_cluster_name != cluster:
        cluster = settings.eks_cluster_name
    settings.eks_cluster_name = cluster
    if region and "aws_region" not in given:
        settings.aws_region = region
    if profile:
        os.environ.setdefault("AWS_PROFILE", profile)
    settings.aws_enabled = True
    logger.info("eks_detected_from_kubeconfig", cluster=cluster, region=settings.aws_region)
