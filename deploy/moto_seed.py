#!/usr/bin/env python3
"""Idempotent seeding of the moto mock-AWS server for eksplain.

Run on the VM against the local moto server (default http://127.0.0.1:5005).
Also runs from the eksplain-moto systemd unit (ExecStartPost) on every start, because moto keeps
its state in memory only. It therefore waits for the server to accept connections first.
Safe to re-run: every create_* call is guarded by a describe/list check first.

Seeds:
  - IAM roles: eksplain-demo-nodegroup-role, eksplain-demo-good-role
    (eksplain-demo-missing-role is intentionally NEVER created — see eks_mock_objects.yaml
    bad-irsa-sa and scenarios/eks.irsa/).
  - VPC with 3 subnets: subnet-a / subnet-b (ample free IPs), subnet-c (/28, nearly exhausted).
  - EKS cluster "demo" (deliberately old version) and no add-on data, because
    moto does not implement the EKS add-on APIs.
  - 2 nodegroups: ng-standard-1 (role eksplain-demo-nodegroup-role, matches k3s node label),
    ng-spot-1 (role eksplain-demo-nodegroup-role as well, ACTIVE) -- kept both valid at baseline
    so eks.auth / eks.nodegroup have no false positive; the EKS version fault and the
    IRSA fault above are the baseline's deliberate findings.
"""
from __future__ import annotations

import os
import sys
import time
import urllib.error
import urllib.request

import boto3
from botocore.exceptions import ClientError

ENDPOINT = os.environ.get("MOTO_ENDPOINT", "http://127.0.0.1:5005")
REGION = "us-east-1"
ACCOUNT_ID = "123456789012"

session = boto3.session.Session(
    aws_access_key_id="eksplain",
    aws_secret_access_key="eksplain",
    region_name=REGION,
)
iam = session.client("iam", endpoint_url=ENDPOINT)
ec2 = session.client("ec2", endpoint_url=ENDPOINT)
eks = session.client("eks", endpoint_url=ENDPOINT)

TRUST_POLICY = """{
  "Version": "2012-10-17",
  "Statement": [{"Effect": "Allow", "Principal": {"Service": "ec2.amazonaws.com"}, "Action": "sts:AssumeRole"}]
}"""


def wait_for_moto(timeout_s: float = 120.0) -> None:
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            urllib.request.urlopen(f"{ENDPOINT}/moto-api/data.json", timeout=5).close()
            return
        except (urllib.error.URLError, OSError):
            if time.monotonic() >= deadline:
                raise
            time.sleep(1)


def ensure_role(name: str) -> str:
    try:
        resp = iam.get_role(RoleName=name)
        print(f"iam role {name}: exists")
        return resp["Role"]["Arn"]
    except ClientError as e:
        if e.response["Error"]["Code"] != "NoSuchEntity":
            raise
    resp = iam.create_role(RoleName=name, AssumeRolePolicyDocument=TRUST_POLICY)
    print(f"iam role {name}: created")
    return resp["Role"]["Arn"]


def ensure_vpc_and_subnets() -> dict[str, str]:
    vpcs = ec2.describe_vpcs(Filters=[{"Name": "tag:Name", "Values": ["eksplain-demo-vpc"]}])["Vpcs"]
    if vpcs:
        vpc_id = vpcs[0]["VpcId"]
        print(f"vpc eksplain-demo-vpc: exists ({vpc_id})")
    else:
        vpc = ec2.create_vpc(CidrBlock="10.0.0.0/16")["Vpc"]
        vpc_id = vpc["VpcId"]
        ec2.create_tags(Resources=[vpc_id], Tags=[{"Key": "Name", "Value": "eksplain-demo-vpc"}])
        print(f"vpc eksplain-demo-vpc: created ({vpc_id})")

    wanted = {
        "eksplain-subnet-a": ("10.0.1.0/24", "us-east-1a"),
        "eksplain-subnet-b": ("10.0.2.0/24", "us-east-1b"),
        "eksplain-subnet-c": ("10.0.3.0/28", "us-east-1c"),  # deliberately nearly exhausted
    }
    subnet_ids: dict[str, str] = {}
    existing = ec2.describe_subnets(Filters=[{"Name": "vpc-id", "Values": [vpc_id]}])["Subnets"]
    existing_by_name = {
        t["Value"]: s["SubnetId"]
        for s in existing
        for t in s.get("Tags", [])
        if t["Key"] == "Name"
    }
    for name, (cidr, az) in wanted.items():
        if name in existing_by_name:
            subnet_ids[name] = existing_by_name[name]
            print(f"subnet {name}: exists ({subnet_ids[name]})")
            continue
        s = ec2.create_subnet(VpcId=vpc_id, CidrBlock=cidr, AvailabilityZone=az)["Subnet"]
        ec2.create_tags(Resources=[s["SubnetId"]], Tags=[{"Key": "Name", "Value": name}])
        subnet_ids[name] = s["SubnetId"]
        print(f"subnet {name}: created ({s['SubnetId']})")
    return subnet_ids


def ensure_cluster(nodegroup_role_arn: str, subnet_ids: list[str]) -> None:
    try:
        eks.describe_cluster(name="demo")
        print("eks cluster demo: exists")
    except ClientError as e:
        if e.response["Error"]["Code"] not in ("ResourceNotFoundException",):
            raise
        eks.create_cluster(
            name="demo",
            version="1.27",  # deliberately old -> eks.version finding
            roleArn=nodegroup_role_arn,
            resourcesVpcConfig={"subnetIds": subnet_ids},
        )
        print("eks cluster demo: created")

    for ng_name, role_arn in [
        ("ng-standard-1", nodegroup_role_arn),
        ("ng-spot-1", nodegroup_role_arn),
    ]:
        try:
            eks.describe_nodegroup(clusterName="demo", nodegroupName=ng_name)
            print(f"eks nodegroup {ng_name}: exists")
        except ClientError as e:
            if e.response["Error"]["Code"] not in ("ResourceNotFoundException",):
                raise
            eks.create_nodegroup(
                clusterName="demo",
                nodegroupName=ng_name,
                nodeRole=role_arn,
                subnets=subnet_ids,
            )
            print(f"eks nodegroup {ng_name}: created")


def main() -> int:
    print(f"seeding moto at {ENDPOINT}")
    wait_for_moto()
    nodegroup_role_arn = ensure_role("eksplain-demo-nodegroup-role")
    ensure_role("eksplain-demo-good-role")
    # eksplain-demo-missing-role intentionally never created.

    subnet_ids = ensure_vpc_and_subnets()
    ensure_cluster(nodegroup_role_arn, list(subnet_ids.values()))

    print("moto_seed: done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
