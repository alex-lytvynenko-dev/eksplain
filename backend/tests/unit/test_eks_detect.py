"""EKS settings taken from the kubeconfig that `aws eks update-kubeconfig` writes."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from eksplain.config import Settings
from eksplain.eks_detect import apply_eks_defaults

ARGS = ["--region", "eu-central-1", "eks", "get-token", "--cluster-name", "prod"]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("AWS_PROFILE", "EKSPLAIN_AWS_ENABLED", "EKSPLAIN_AWS_ENDPOINT_URL"):
        monkeypatch.delenv(name, raising=False)


def _kubeconfig(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, user: dict[str, object]) -> None:
    path = tmp_path / "config"
    document = {
        "current-context": "c",
        "contexts": [{"name": "c", "context": {"user": "u", "cluster": "x"}}],
        "users": [{"name": "u", "user": user}],
    }
    path.write_text(yaml.safe_dump(document))
    monkeypatch.setenv("KUBECONFIG", str(path))


def test_eks_context_sets_cluster_and_region(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _kubeconfig(tmp_path, monkeypatch, {"exec": {"command": "aws", "args": ARGS}})
    settings = Settings()
    apply_eks_defaults(settings)
    assert settings.aws_collection_enabled
    assert (settings.eks_cluster_name, settings.aws_region) == ("prod", "eu-central-1")


def test_explicit_settings_win(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _kubeconfig(tmp_path, monkeypatch, {"exec": {"command": "aws", "args": ARGS}})
    settings = Settings(eks_cluster_name="other", aws_region="us-west-2")
    apply_eks_defaults(settings)
    assert (settings.eks_cluster_name, settings.aws_region) == ("other", "us-west-2")

    disabled = Settings(aws_enabled=False)
    apply_eks_defaults(disabled)
    assert not disabled.aws_collection_enabled

    mock = Settings(aws_endpoint_url="http://moto:5005")
    apply_eks_defaults(mock)
    assert mock.eks_cluster_name == "demo"


def test_other_clusters_stay_kubernetes_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _kubeconfig(tmp_path, monkeypatch, {"token": "abc"})
    settings = Settings()
    apply_eks_defaults(settings)
    assert not settings.aws_collection_enabled
