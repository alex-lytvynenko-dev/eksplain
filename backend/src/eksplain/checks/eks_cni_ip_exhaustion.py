"""eks.cni.ip_exhaustion — detects VPC CNI IP exhaustion risk, from two independent
trigger conditions (either is sufficient on its own):

1. **Subnet free-IP exhaustion**: any subnet's `AvailableIpAddressCount` (from
   `AwsSnapshot.subnets`) is below `settings.subnet_low_ip_threshold` (default 20,
   `EKSPLAIN_SUBNET_LOW_IP_THRESHOLD`). Live-tested: the mock environment's
   `eksplain-subnet-c` is seeded as a near-exhausted /28 (see
   `deploy/moto_seed.py`) specifically so this fires against the live baseline with
   no scenario setup needed.
2. **The CNI refused an address**: a Pending pod that has a node and a
   `FailedCreatePodSandBox` event saying "failed to assign an IP address". This is what
   the kubelet reports, so it holds with prefix delegation and custom max-pods, and on
   self-managed and Karpenter nodes.

Signal 2 needs no AWS data; signal 1 is skipped if `snapshot.aws` is None.
"""

from __future__ import annotations

from datetime import UTC, datetime

from eksplain.checks.base import Snapshot, index_events_by_pod
from eksplain.config import settings
from eksplain.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "eks.cni.ip_exhaustion"
DOCS_LINK = "docs/checks.md#ekscniipexhaustion"

# What the VPC CNI answers when it has no address left for a new pod.
_NO_ADDRESS = "failed to assign an ip address"


class EksCniIpExhaustionCheck:
    id = CHECK_ID
    title = "VPC CNI IP address exhaustion risk"
    category = Category.EKS_NETWORKING

    def run(self, snapshot: Snapshot) -> list[Finding]:
        findings: list[Finding] = []
        findings.extend(self._subnet_findings(snapshot))
        findings.extend(self._node_findings(snapshot))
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

    def _node_findings(self, snapshot: Snapshot) -> list[Finding]:
        events_by_pod = index_events_by_pod(snapshot.cluster.events)
        waiting: dict[str, dict[str, str]] = {}  # node -> pod -> message
        for pod in snapshot.cluster.pods:
            if pod.phase != "Pending" or pod.node_name is None:
                continue  # a pod that runs has its address by now
            for event in events_by_pod.get((pod.namespace, pod.name), []):
                if (
                    event.reason == "FailedCreatePodSandBox"
                    and _NO_ADDRESS in event.message.lower()
                ):
                    pods = waiting.setdefault(pod.node_name, {})
                    pods[f"{pod.namespace}/{pod.name}"] = event.message

        nodes = {node.name: node for node in snapshot.cluster.nodes}
        findings: list[Finding] = []
        for node_name, pods in waiting.items():
            node = nodes.get(node_name)
            resource = ResourceRef(kind="Node", name=node_name, uid=node.uid if node else None)
            evidence: dict[str, object] = {
                "instance_type": node.instance_type if node else None,
                "waiting_pods": sorted(pods),
                "event_messages": sorted(set(pods.values()))[:3],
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
                        f"The VPC CNI has no IP address left for {len(pods)} pod(s) on node "
                        f"'{node_name}', so they cannot start. Either its subnet is full or "
                        "the instance type holds no more addresses."
                    ),
                    remediation=(
                        "Check the free addresses of the node's subnet. Add a subnet, use "
                        "larger instance types or more nodes, or turn on prefix delegation."
                    ),
                    docs_link=DOCS_LINK,
                    timestamp=datetime.now(UTC),
                )
            )
        return findings


check = EksCniIpExhaustionCheck()
