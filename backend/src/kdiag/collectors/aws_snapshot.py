"""Pydantic models for a point-in-time snapshot of AWS/EKS state (via moto or real AWS).

Phase 2's three checks don't use any of this (they're purely k8s-side), but the shape
here gives Phase 3's EKS checks (eks.version, eks.cni.ip_exhaustion, eks.auth, eks.irsa,
eks.nodegroup, ...) something to extend rather than design from scratch. Only
`describe_cluster`, nodegroups and subnets are populated eagerly by aws_collector.py in
Phase 2; IAM role lookups are looked up on demand (see `IamRoleInfo` / the
`iam_roles` cache) because Phase 3's eks.irsa check needs per-ARN lookups, not a bulk
list.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class EksClusterInfo(BaseModel):
    name: str
    version: str
    status: str
    arn: str
    tags: dict[str, str] = Field(default_factory=dict)


class NodegroupInfo(BaseModel):
    name: str
    status: str
    role_arn: str | None = None
    subnet_ids: list[str] = Field(default_factory=list)


class SubnetInfo(BaseModel):
    subnet_id: str
    cidr_block: str | None = None
    availability_zone: str | None = None
    available_ip_address_count: int | None = None


class IamRoleInfo(BaseModel):
    arn: str
    exists: bool


class AwsSnapshot(BaseModel):
    cluster: EksClusterInfo | None = None
    nodegroups: list[NodegroupInfo] = Field(default_factory=list)
    subnets: list[SubnetInfo] = Field(default_factory=list)
    iam_roles: dict[str, IamRoleInfo] = Field(default_factory=dict)
    """ARN -> lookup result, populated lazily/on-demand by checks that need it."""
    collected_at: datetime
