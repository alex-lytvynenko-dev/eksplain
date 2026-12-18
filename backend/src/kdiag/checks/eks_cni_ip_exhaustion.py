"""eks.cni.ip_exhaustion — detects VPC CNI IP exhaustion risk, from two independent
trigger conditions (either is sufficient on its own):

1. **Subnet free-IP exhaustion**: any subnet's `AvailableIpAddressCount` (from
   `AwsSnapshot.subnets`) is below `settings.subnet_low_ip_threshold` (default 20,
   `KDIAG_SUBNET_LOW_IP_THRESHOLD`). Live-tested: the mock environment's
   `kdiag-subnet-c` is seeded as a near-exhausted /28 (DECISIONS: see
   `deploy/moto_seed.py`) specifically so this fires against the live baseline with
   no scenario setup needed.
2. **Pods-per-node exceeding the instance type's max-pods**: compares the number of
   pods currently scheduled on a node (`pod.node_name` match, any non-terminal
   phase) against a static `MAX_PODS_BY_INSTANCE_TYPE` lookup keyed by the node's
   `node.kubernetes.io/instance-type` label (DECISIONS D22). Unit-fixture-tested
   only — scheduling 29+ real pods onto the VM's single shared k3s node to trigger
   this live would risk resource exhaustion on a host every other scenario also
   depends on, which the project's "diagnose, fix, retry... simplest fallback"
   guidance and the project's general safety posture (see DECISIONS D20 for the
   same reasoning applied to `node.notready`) argue against.

This check does not require `AwsSnapshot` to be present for signal 2 (purely
k8s-side); signal 1 is skipped if `snapshot.aws` is None.
"""

from __future__ import annotations

from datetime import UTC, datetime

from kdiag.checks.base import Snapshot
from kdiag.config import settings
from kdiag.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "eks.cni.ip_exhaustion"
DOCS_LINK = "docs/checks.md#ekscniipexhaustion"

# Documented assumption, NOT an authoritative AWS table (DECISIONS D22): approximate
# max-pods-per-node figures for common EC2 instance types, modelled on the real
# ENI/IP-based formula AWS's `eni-max-pods.txt` publishes for the VPC CNI's default
# (non-prefix-delegation) mode. Illustrative, not guaranteed to match the exact
# published numbers for every type.
MAX_PODS_BY_INSTANCE_TYPE: dict[str, int] = {
    "t3.small": 11,
    "t3.medium": 17,
    "t3.large": 35,
    "m5.large": 29,
    "m5.xlarge": 58,
    "m5.2xlarge": 58,
    "c5.large": 29,
    "c5.xlarge": 58,
    "r5.large": 29,
}

_NON_TERMINAL_PHASES = {"Running", "Pending"}


class EksCniIpExhaustionCheck:
    id = CHECK_ID
    title = "VPC CNI IP address exhaustion risk"
    category = Category.EKS_NETWORKING

    def run(self, snapshot: Snapshot) -> list[Finding]:
        findings: list[Finding] = []
        findings.extend(self._subnet_findings(snapshot))
        findings.extend(self._max_pods_findings(snapshot))
        return findings

    def _subnet_findings(self, snapshot: Snapshot) -> list[Finding]:
        if snapshot.aws is None:
            return []
        findings: list[Finding] = []
        for subnet in snapshot.aws.subnets:
            available = subnet.available_ip_address_count
            if available is None or available >= settings.subnet_low_ip_threshold:
                continue
            resource = ResourceRef(kind="Subnet", name=subnet.subnet_id)
            evidence: dict[str, object] = {
                "available_ip_address_count": available,
                "threshold": settings.subnet_low_ip_threshold,
                "availability_zone": subnet.availability_zone,
                "cidr_block": subnet.cidr_block,
            }
            findings.append(
                Finding(
                    id=Finding.make_id(CHECK_ID, resource),
                    check_id=CHECK_ID,
                    title=self.title,
                    severity=Severity.HIGH,
                    category=self.category,
                    resource=resource,
                    evidence=evidence,
                    probable_cause=(
                        f"Subnet '{subnet.subnet_id}' has only {available} free IP address(es) "
                        f"left, below the {settings.subnet_low_ip_threshold}-address threshold — "
                        "new pods/nodes scheduled into this subnet may soon fail to get an IP."
                    ),
                    remediation=(
                        "Add a larger/additional subnet to the nodegroup, or free unused "
                        "ENIs/IPs. For VPC CNI, consider enabling prefix delegation to reduce "
                        "IP consumption per node."
                    ),
                    docs_link=DOCS_LINK,
                    timestamp=datetime.now(UTC),
                )
            )
        return findings

    def _max_pods_findings(self, snapshot: Snapshot) -> list[Finding]:
        pods_per_node: dict[str, int] = {}
        for pod in snapshot.cluster.pods:
            if pod.node_name is None or pod.phase not in _NON_TERMINAL_PHASES:
                continue
            pods_per_node[pod.node_name] = pods_per_node.get(pod.node_name, 0) + 1

        nodes_by_name = {node.name: node for node in snapshot.cluster.nodes}
        findings: list[Finding] = []
        for node_name, pod_count in pods_per_node.items():
            node = nodes_by_name.get(node_name)
            if node is None or node.instance_type is None:
                continue
            max_pods = MAX_PODS_BY_INSTANCE_TYPE.get(node.instance_type)
            if max_pods is None or pod_count <= max_pods:
                continue
            resource = ResourceRef(kind="Node", name=node.name, uid=node.uid)
            evidence: dict[str, object] = {
                "instance_type": node.instance_type,
                "pod_count": pod_count,
                "max_pods": max_pods,
            }
            findings.append(
                Finding(
                    id=Finding.make_id(CHECK_ID, resource),
                    check_id=CHECK_ID,
                    title=self.title,
                    severity=Severity.HIGH,
                    category=self.category,
                    resource=resource,
                    evidence=evidence,
                    probable_cause=(
                        f"Node '{node.name}' ({node.instance_type}) has {pod_count} pods "
                        f"scheduled, above the documented max-pods figure of {max_pods} for "
                        "this instance type — new pods may fail to get an IP from this node's "
                        "ENIs."
                    ),
                    remediation=(
                        "Scale out (add nodes) or move to a larger instance type with more "
                        "ENI/IP capacity, or enable VPC CNI prefix delegation to raise the "
                        "effective max-pods for this instance type."
                    ),
                    docs_link=DOCS_LINK,
                    timestamp=datetime.now(UTC),
                )
            )
        return findings


check = EksCniIpExhaustionCheck()
