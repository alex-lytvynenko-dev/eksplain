"""AWS collector smoke test using moto's in-process `@mock_aws` decorator (not the
VM's standalone moto server — DECISIONS: unit tests use @mock_aws, e2e/manual use the
VM's moto server over HTTP)."""

from __future__ import annotations

import boto3
import boto3.session
import pytest
from moto import mock_aws

from kdiag.collectors.aws_collector import EKS_CLUSTER_NAME, collect_aws_snapshot
from kdiag.config import settings

_TRUST_POLICY = (
    '{"Version":"2012-10-17","Statement":[{"Effect":"Allow",'
    '"Principal":{"Service":"ec2.amazonaws.com"},"Action":"sts:AssumeRole"}]}'
)


class _DropEndpointUrlSession(boto3.session.Session):
    """moto's `@mock_aws` decorator intercepts requests by matching each service's
    real default endpoint URL pattern — unlike the VM's standalone moto *server*
    (DECISIONS D4), which accepts one arbitrary host:port for every service and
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
    monkeypatch.setattr(boto3.session, "Session", _DropEndpointUrlSession)

    iam = boto3.client("iam", region_name=region)
    role = iam.create_role(RoleName="kdiag-test-role", AssumeRolePolicyDocument=_TRUST_POLICY)

    ec2 = boto3.client("ec2", region_name=region)
    vpc = ec2.create_vpc(CidrBlock="10.0.0.0/16")["Vpc"]
    subnet = ec2.create_subnet(VpcId=vpc["VpcId"], CidrBlock="10.0.1.0/24")["Subnet"]

    eks = boto3.client("eks", region_name=region)
    eks.create_cluster(
        name=EKS_CLUSTER_NAME,
        version="1.27",
        roleArn=role["Role"]["Arn"],
        resourcesVpcConfig={"subnetIds": [subnet["SubnetId"]]},
        tags={"kdiag.io/addon-vpc-cni-version": "v1.12.0-eksbuild.1"},
    )
    eks.create_nodegroup(
        clusterName=EKS_CLUSTER_NAME,
        nodegroupName="ng-test",
        nodeRole=role["Role"]["Arn"],
        subnets=[subnet["SubnetId"]],
    )

    snapshot = collect_aws_snapshot()

    assert snapshot is not None
    assert snapshot.cluster is not None
    assert snapshot.cluster.name == EKS_CLUSTER_NAME
    assert snapshot.cluster.version == "1.27"
    assert snapshot.cluster.tags.get("kdiag.io/addon-vpc-cni-version") == "v1.12.0-eksbuild.1"
    assert len(snapshot.nodegroups) == 1
    assert snapshot.nodegroups[0].name == "ng-test"
    assert len(snapshot.subnets) == 1
    assert snapshot.subnets[0].subnet_id == subnet["SubnetId"]


def test_collect_aws_snapshot_returns_none_without_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "aws_endpoint_url", None)
    assert collect_aws_snapshot() is None
