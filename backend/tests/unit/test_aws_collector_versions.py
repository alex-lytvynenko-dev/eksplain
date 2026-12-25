"""The optional EKS calls behind eks.version: DescribeClusterVersions, ListAddons,
DescribeAddon and DescribeAddonVersions. moto implements none of them, so botocore's
event system answers every EKS request here and nothing reaches the network. The real
client still builds the requests, parses the JSON and follows `nextToken`."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

import boto3.session
import pytest
from botocore.awsrequest import AWSResponse

from eksplain.collectors.aws_collector import collect_aws_snapshot
from eksplain.collectors.aws_snapshot import AwsSnapshot, VersionSupportInfo
from eksplain.config import settings

_CLUSTER = {
    "name": "prod",
    "version": "1.34",
    "status": "ACTIVE",
    "arn": "arn:aws:eks:eu-central-1:123456789012:cluster/prod",
    "tags": {"team": "platform"},
}
_NODEGROUP = {
    "nodegroupName": "ng-1",
    "status": "ACTIVE",
    "nodeRole": "arn:aws:iam::123456789012:role/node",
    "subnets": ["subnet-1"],
}
_SUBNETS_XML = (
    '<DescribeSubnetsResponse xmlns="http://ec2.amazonaws.com/doc/2016-11-15/"><subnetSet>'
    "<item><subnetId>subnet-1</subnetId></item></subnetSet></DescribeSubnetsResponse>"
)
_ROLE_ARN = "arn:aws:iam::123456789012:role/app"
_ROLE_XML = (
    '<GetRoleResponse xmlns="https://iam.amazonaws.com/doc/2010-05-08/"><GetRoleResult><Role>'
    "<RoleName>app</RoleName></Role></GetRoleResult></GetRoleResponse>"
)

Reply = tuple[int, str]
Query = dict[str, str]


def _ok(body: object) -> Reply:
    return 200, json.dumps(body)


_FAILURES: dict[str, Reply] = {
    "access denied": (403, '{"__type": "AccessDeniedException", "message": "not authorized"}'),
    "unsupported endpoint": (404, "Not yet implemented"),
    "not json": (200, "<html>proxy error</html>"),
    "missing fields": (200, "{}"),
    "wrong types": (
        200,
        '{"clusterVersions": [7], "addon": "x",'
        ' "addons": [{"addonName": "vpc-cni", "addonVersions": 7}]}',
    ),
}


class _Raw:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def stream(self, **_: object) -> Any:
        yield self._body


class FakeAws:
    """Routes requests by path. Tests replace entries in `routes`."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, Query]] = []
        self.routes: dict[str, Callable[[Query], Reply]] = {
            "/clusters/prod": lambda q: _ok({"cluster": _CLUSTER}),
            "/clusters/prod/node-groups": lambda q: _ok({"nodegroups": ["ng-1"]}),
            "/clusters/prod/node-groups/ng-1": lambda q: _ok({"nodegroup": _NODEGROUP}),
            "/cluster-versions": self._cluster_versions,
            "/clusters/prod/addons": self._addons,
            "/clusters/prod/addons/vpc-cni": lambda q: self._addon("vpc-cni", "v1.18.0-eksbuild.1"),
            "/clusters/prod/addons/coredns": lambda q: self._addon("coredns", "v1.12.1-eksbuild.2"),
            "/addons/supported-versions": self._addon_versions,
        }

    @staticmethod
    def _addon(name: str, version: str) -> Reply:
        return _ok({"addon": {"addonName": name, "addonVersion": version}})

    @staticmethod
    def _cluster_versions(query: Query) -> Reply:
        if "nextToken" not in query:
            newer = {"clusterVersion": "1.35", "versionStatus": "STANDARD_SUPPORT"}
            return _ok({"clusterVersions": [newer], "nextToken": "page2"})
        entry = {
            "clusterVersion": "1.34",
            "versionStatus": "EXTENDED_SUPPORT",
            # Epoch seconds, as in the API reference: 2026-12-02 and 2027-12-02, 00:00 UTC.
            "endOfStandardSupportDate": 1796169600,
            "endOfExtendedSupportDate": 1827705600,
        }
        outposts = {
            "clusterVersion": "1.34",
            "clusterType": "eks-local-outposts",
            "versionStatus": "UNSUPPORTED",
        }
        return _ok({"clusterVersions": [outposts, entry | {"clusterType": "eks"}]})

    @staticmethod
    def _addons(query: Query) -> Reply:
        if "nextToken" not in query:
            return _ok({"addons": ["vpc-cni"], "nextToken": "page2"})
        return _ok({"addons": ["coredns"]})

    @staticmethod
    def _addon_versions(query: Query) -> Reply:
        assert query["kubernetesVersion"] == "1.34"
        page = 2 if "nextToken" in query else 1
        versions = [
            {
                "addonVersion": f"v1.20.{page}-eksbuild.1",
                "compatibilities": [{"clusterVersion": "1.34"}, {"clusterVersion": "1.33"}],
            },
            {
                "addonVersion": f"v1.10.{page}-eksbuild.1",
                "compatibilities": [{"clusterVersion": "1.27"}],
            },
        ]
        other = {
            "addonVersion": "v0.0.1-eksbuild.1",
            "compatibilities": [{"clusterVersion": "1.34"}],
        }
        body: dict[str, object] = {
            "addons": [
                {"addonName": "other-addon", "addonVersions": [other]},
                {"addonName": query["addonName"], "addonVersions": versions},
            ]
        }
        return _ok(body | ({"nextToken": "page2"} if page == 1 else {}))

    def __call__(self, request: Any, **_: object) -> AWSResponse:
        url = urlsplit(request.url)
        host = url.netloc.split(".")[0]
        if host == "ec2":
            status, body = 200, _SUBNETS_XML
        elif host == "iam":
            status, body = 200, _ROLE_XML
        else:
            path = unquote(url.path)
            query = {key: values[0] for key, values in parse_qs(url.query).items()}
            self.requests.append((path, query))
            status, body = self.routes[path](query)
        return AWSResponse(request.url, status, {}, _Raw(body.encode()))


@pytest.fixture
def aws(monkeypatch: pytest.MonkeyPatch) -> FakeAws:
    fake = FakeAws()

    class FakeSession(boto3.session.Session):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(aws_access_key_id="test", aws_secret_access_key="test", **kwargs)
            self.events.register("before-send", fake)

    monkeypatch.setattr(boto3.session, "Session", FakeSession)
    monkeypatch.setattr(settings, "aws_region", "eu-central-1")
    monkeypatch.setattr(settings, "aws_endpoint_url", None)
    monkeypatch.setattr(settings, "aws_enabled", True)
    monkeypatch.setattr(settings, "eks_cluster_name", "prod")
    return fake


def _collect() -> AwsSnapshot:
    """Collects, and checks that the core of the snapshot is there."""
    snapshot = collect_aws_snapshot([_ROLE_ARN])
    assert snapshot is not None
    assert snapshot.cluster is not None and snapshot.cluster.version == "1.34"
    assert [ng.name for ng in snapshot.nodegroups] == ["ng-1"]
    assert [subnet.subnet_id for subnet in snapshot.subnets] == ["subnet-1"]
    assert snapshot.iam_roles[_ROLE_ARN].exists
    return snapshot


def test_collects_support_dates_and_addons_across_pages(aws: FakeAws) -> None:
    snapshot = _collect()

    assert snapshot.version_support == VersionSupportInfo(
        version_status="EXTENDED_SUPPORT",
        end_of_standard_support=date(2026, 12, 2),
        end_of_extended_support=date(2027, 12, 2),
    )
    compatible = ["v1.20.1-eksbuild.1", "v1.20.2-eksbuild.1"]
    assert snapshot.addons is not None
    assert [(a.name, a.version, a.compatible_versions) for a in snapshot.addons] == [
        ("vpc-cni", "v1.18.0-eksbuild.1", compatible),
        ("coredns", "v1.12.1-eksbuild.2", compatible),
    ]
    assert ("/cluster-versions", {"includeAll": "true"}) in aws.requests


def test_support_date_with_an_offset_is_converted_to_utc(aws: FakeAws) -> None:
    entry = {"clusterVersion": "1.34", "endOfStandardSupportDate": "2026-12-01T16:00:00-08:00"}
    aws.routes["/cluster-versions"] = lambda q: _ok({"clusterVersions": [entry]})

    # The entry has no clusterType, which is accepted.
    assert _collect().version_support == VersionSupportInfo(
        end_of_standard_support=date(2026, 12, 2)
    )


def test_version_listed_only_for_another_cluster_type_is_not_listed(aws: FakeAws) -> None:
    entry = {
        "clusterVersion": "1.34",
        "clusterType": "eks-local-outposts",
        "versionStatus": "UNSUPPORTED",
    }
    aws.routes["/cluster-versions"] = lambda q: _ok({"clusterVersions": [entry]})

    assert _collect().version_support == VersionSupportInfo()


def test_collected_and_empty_differs_from_not_collected(aws: FakeAws) -> None:
    aws.routes["/cluster-versions"] = lambda q: _ok({"clusterVersions": []})
    aws.routes["/clusters/prod/addons"] = lambda q: _ok({"addons": []})
    snapshot = _collect()

    assert snapshot.version_support == VersionSupportInfo()
    assert snapshot.addons == []


@pytest.mark.parametrize("failure", _FAILURES)
def test_cluster_versions_failure_is_isolated(aws: FakeAws, failure: str) -> None:
    aws.routes["/cluster-versions"] = lambda q: _FAILURES[failure]
    snapshot = _collect()

    assert snapshot.version_support is None
    assert snapshot.addons is not None and len(snapshot.addons) == 2


@pytest.mark.parametrize("failure", _FAILURES)
def test_list_addons_failure_is_isolated(aws: FakeAws, failure: str) -> None:
    aws.routes["/clusters/prod/addons"] = lambda q: _FAILURES[failure]
    snapshot = _collect()

    assert snapshot.addons is None
    assert snapshot.version_support is not None


@pytest.mark.parametrize("failure", _FAILURES)
def test_one_failing_addon_does_not_lose_the_others(aws: FakeAws, failure: str) -> None:
    aws.routes["/clusters/prod/addons/vpc-cni"] = lambda q: _FAILURES[failure]
    snapshot = _collect()

    assert snapshot.addons is not None
    vpc_cni, coredns = snapshot.addons
    assert vpc_cni.version is None
    assert vpc_cni.compatible_versions
    assert coredns.version == "v1.12.1-eksbuild.2"


@pytest.mark.parametrize("failure", _FAILURES)
def test_addon_versions_failure_is_isolated(aws: FakeAws, failure: str) -> None:
    normal = aws.routes["/addons/supported-versions"]
    aws.routes["/addons/supported-versions"] = lambda q: (
        _FAILURES[failure] if q["addonName"] == "vpc-cni" else normal(q)
    )
    snapshot = _collect()

    assert snapshot.addons is not None
    vpc_cni, coredns = snapshot.addons
    assert vpc_cni.version == "v1.18.0-eksbuild.1"
    assert vpc_cni.compatible_versions is None
    assert coredns.compatible_versions


def test_all_optional_calls_denied(aws: FakeAws) -> None:
    """An existing installation whose IAM role predates these calls."""
    for path in ("/cluster-versions", "/clusters/prod/addons", "/addons/supported-versions"):
        aws.routes[path] = lambda q: _FAILURES["access denied"]
    snapshot = _collect()

    assert snapshot.version_support is None
    assert snapshot.addons is None
