"""Pydantic models for a point-in-time snapshot of AWS/EKS state (via moto or real AWS).

The pod-level checks don't use any of this (they're purely k8s-side); the shape
here serves the EKS checks (eks.version, eks.cni.ip_exhaustion, eks.auth, eks.irsa,
eks.nodegroup, ...) and is meant to be extended. `describe_cluster`, nodegroups,
subnets, the cluster version's support dates and the managed add-ons are populated
eagerly by aws_collector.py; IAM roles are looked up on demand (see `IamRoleInfo` / the
`iam_roles` cache) because the eks.irsa check needs per-ARN lookups, not a bulk
list.

Version support and add-ons are optional data: `None` means "not collected" (for
example, the IAM permission is missing), which is different from "collected and empty".
"""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field


class EksClusterInfo(BaseModel):
    name: str
    version: str
    status: str
    arn: str
    tags: dict[str, str] = Field(default_factory=dict)
    authentication_mode: str | None = None
    """`CONFIG_MAP`, `API_AND_CONFIG_MAP` or `API`. None if AWS did not say."""
    auto_mode: bool = False
    """EKS Auto Mode runs the nodes, DNS, load balancing and block storage."""


class NodegroupInfo(BaseModel):
    name: str
    status: str
    role_arn: str | None = None
    subnet_ids: list[str] = Field(default_factory=list)
    health_issues: list[str] = Field(default_factory=list)
    """`health.issues` of DescribeNodegroup as "code: message"."""


class SubnetInfo(BaseModel):
    subnet_id: str
    cidr_block: str | None = None
    availability_zone: str | None = None
    available_ip_address_count: int | None = None


class IamRoleInfo(BaseModel):
    arn: str
    exists: bool


class VersionSupportInfo(BaseModel):
    """What DescribeClusterVersions says about the cluster's Kubernetes version. Every
    field is optional in the API. All fields `None` means that the call worked but AWS
    does not list the version. Dates are UTC."""

    version_status: str | None = None
    """`STANDARD_SUPPORT`, `EXTENDED_SUPPORT` or `UNSUPPORTED`."""
    end_of_standard_support: date | None = None
    end_of_extended_support: date | None = None


class AddonInfo(BaseModel):
    """An EKS-managed add-on. Self-managed add-ons are not in ListAddons."""

    name: str
    version: str | None = None
    """`None`: not collected (DescribeAddon failed)."""
    compatible_versions: list[str] | None = None
    """Versions AWS lists as compatible with the cluster's Kubernetes version.
    `None`: not collected. `[]`: AWS lists none."""


class AwsSnapshot(BaseModel):
    cluster: EksClusterInfo | None = None
    nodegroups: list[NodegroupInfo] = Field(default_factory=list)
    subnets: list[SubnetInfo] = Field(default_factory=list)
    iam_roles: dict[str, IamRoleInfo] = Field(default_factory=dict)
    """ARN -> lookup result, populated lazily/on-demand by checks that need it."""
    version_support: VersionSupportInfo | None = None
    """`None`: not collected."""
    addons: list[AddonInfo] | None = None
    """`None`: not collected. `[]`: the cluster has no managed add-ons."""
    collected_at: datetime
