"""AWS collector smoke test using moto's in-process `@mock_aws` decorator (not the
VM's standalone moto server — unit tests use @mock_aws, e2e/manual use the
VM's moto server over HTTP)."""

from __future__ import annotations

import boto3
import boto3.session
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from eksplain.collectors.aws_collector import _lookup_iam_roles, collect_aws_snapshot
from eksplain.config import settings

_TRUST_POLICY = (
    '{"Version":"2012-10-17","Statement":[{"Effect":"Allow",'
    '"Principal":{"Service":"ec2.amazonaws.com"},"Action":"sts:AssumeRole"}]}'
)


_CLUSTER_NAME = "demo"


class _DropEndpointUrlSession(boto3.session.Session):
    """moto's `@mock_aws` decorator intercepts requests by matching each service's
    real default endpoint URL pattern — unlike the VM's standalone moto *server*,
    which accepts one arbitrary host:port for every service and
    routes by request content. A custom `endpoint_url` (as production code passes,
    pointed at the moto server) therefore bypasses the decorator's interception and
    can even get misrouted to a different service's mock backend. This test-only
    Session subclass drops `endpoint_url` before delegating to the real boto3
    client constructor, so the collector's production code path (which always
    passes `endpoint_url=settings.aws_endpoint_url`) can still be exercised as-is
    under `@mock_aws`."""

    def client(self, *args: object, **kwargs: object) -> object:
        kwargs.pop("endpoint_url", None)
        return super().client(*args, **kwargs)  # type: ignore[arg-type]


@mock_aws
def test_collect_aws_snapshot_describes_cluster(monkeypatch: pytest.MonkeyPatch) -> None:
    region = "us-east-1"
    monkeypatch.setattr(settings, "aws_region", region)
    # Any non-empty value is enough to pass the collector's "is AWS configured at
    # all" check; the value itself is stripped before reaching boto3 (see
    # _DropEndpointUrlSession above).
    monkeypatch.setattr(settings, "aws_endpoint_url", "https://moto.invalid:5005")
    monkeypatch.setattr(settings, "aws_enabled", None)
    monkeypatch.setattr(settings, "eks_cluster_name", _CLUSTER_NAME)
    monkeypatch.setattr(boto3.session, "Session", _DropEndpointUrlSession)

    iam = boto3.client("iam", region_name=region)
    role = iam.create_role(RoleName="eksplain-test-role", AssumeRolePolicyDocument=_TRUST_POLICY)

    ec2 = boto3.client("ec2", region_name=region)
    vpc = ec2.create_vpc(CidrBlock="10.0.0.0/16")["Vpc"]
    subnet = ec2.create_subnet(VpcId=vpc["VpcId"], CidrBlock="10.0.1.0/24")["Subnet"]

    eks = boto3.client("eks", region_name=region)
    eks.create_cluster(
        name=_CLUSTER_NAME,
        version="1.27",
        roleArn=role["Role"]["Arn"],
        resourcesVpcConfig={"subnetIds": [subnet["SubnetId"]]},
        tags={"team": "platform"},
    )
    eks.create_nodegroup(
        clusterName=_CLUSTER_NAME,
        nodegroupName="ng-test",
        nodeRole=role["Role"]["Arn"],
        subnets=[subnet["SubnetId"]],
    )

    snapshot = collect_aws_snapshot()

    assert snapshot is not None
    assert snapshot.cluster is not None
    assert snapshot.cluster.name == _CLUSTER_NAME
    assert snapshot.cluster.version == "1.27"
    assert snapshot.cluster.tags == {"team": "platform"}
    # moto implements none of the optional calls, like the lab.
    assert snapshot.version_support is None
    assert snapshot.addons is None
    assert len(snapshot.nodegroups) == 1
    assert snapshot.nodegroups[0].name == "ng-test"
    assert len(snapshot.subnets) == 1
    assert snapshot.subnets[0].subnet_id == subnet["SubnetId"]


def test_collect_aws_snapshot_returns_none_without_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "aws_endpoint_url", None)
    monkeypatch.setattr(settings, "aws_enabled", None)
    assert collect_aws_snapshot() is None


def test_collect_aws_snapshot_returns_none_when_explicitly_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "aws_endpoint_url", "https://moto.invalid:5005")
    monkeypatch.setattr(settings, "aws_enabled", False)
    assert collect_aws_snapshot() is None


class _RecordingSession(boto3.session.Session):
    """Records the endpoint_url each client is created with, then drops it so the
    in-process @mock_aws interception still applies."""

    endpoints: list[object] = []

    def client(self, *args: object, **kwargs: object) -> object:
        _RecordingSession.endpoints.append(kwargs.pop("endpoint_url", "<absent>"))
        return super().client(*args, **kwargs)  # type: ignore[arg-type]


@mock_aws
def test_real_aws_mode_uses_default_endpoints_and_configured_cluster(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """EKSPLAIN_AWS_ENABLED=true with no endpoint URL: collection runs, every client
    gets endpoint_url=None (boto3's per-service AWS defaults), and the cluster named by
    EKSPLAIN_EKS_CLUSTER_NAME is described."""
    region = "us-east-1"
    monkeypatch.setattr(settings, "aws_region", region)
    monkeypatch.setattr(settings, "aws_endpoint_url", "")
    monkeypatch.setattr(settings, "aws_enabled", True)
    monkeypatch.setattr(settings, "eks_cluster_name", "prod-cluster")
    _RecordingSession.endpoints = []
    monkeypatch.setattr(boto3.session, "Session", _RecordingSession)

    iam = boto3.client("iam", region_name=region)
    role = iam.create_role(RoleName="eksplain-prod-role", AssumeRolePolicyDocument=_TRUST_POLICY)
    ec2 = boto3.client("ec2", region_name=region)
    vpc = ec2.create_vpc(CidrBlock="10.1.0.0/16")["Vpc"]
    subnet = ec2.create_subnet(VpcId=vpc["VpcId"], CidrBlock="10.1.1.0/24")["Subnet"]
    eks = boto3.client("eks", region_name=region)
    eks.create_cluster(
        name="prod-cluster",
        version="1.30",
        roleArn=role["Role"]["Arn"],
        resourcesVpcConfig={"subnetIds": [subnet["SubnetId"]]},
    )

    snapshot = collect_aws_snapshot()

    assert snapshot is not None
    assert snapshot.cluster is not None
    assert snapshot.cluster.name == "prod-cluster"
    assert _RecordingSession.endpoints == [None, None, None]


def test_a_failed_role_lookup_is_not_a_missing_role() -> None:
    class Iam:
        def get_role(self, RoleName: str) -> None:
            code = "NoSuchEntity" if RoleName == "gone" else "AccessDenied"
            raise ClientError({"Error": {"Code": code}}, "GetRole")

    arns = ["arn:aws:iam::1:role/gone", "arn:aws:iam::1:role/hidden"]
    results = _lookup_iam_roles(Iam(), arns)

    assert {arn: info.exists for arn, info in results.items()} == {arns[0]: False}
