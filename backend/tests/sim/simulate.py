"""Builds random clusters with known faults, runs every check and compares the findings.

The faults decide the right answer, not a model. Offline: no cluster and no AWS. From backend/:
    .venv/bin/python -m tests.sim.simulate --clusters 1000
"""

from __future__ import annotations

import argparse
import json
import random
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from eksplain.checks.base import Snapshot
from eksplain.checks.registry import CHECKS
from eksplain.collectors.aws_snapshot import (
    AwsSnapshot,
    EksClusterInfo,
    IamRoleInfo,
    NodegroupInfo,
    SubnetInfo,
    VersionSupportInfo,
)
from tests.sim.fake_api import World, ago, collect, meta
from tests.sim.situations import SITUATIONS, Case

CASES_DIR = Path(__file__).parent / "cases"
Key = tuple[str, str, str]  # check, resource kind, resource name

# Differences between the right answer and what eksplain does today. Each one is a decision or a
# fix for later: remove the line when it is done. A test fails if a line is no longer true.
KNOWN_GAPS = {
    "crashloop_init": "init containers are not read, so the crash is not reported",
    "imagepull_init": "init containers are not read, so the pull error is not reported",
    "imagepull_invalid_name": "InvalidImageName is not recognised",
    "oom_job_failed": "OOMKilled is only read from the previous run of a container",
    "pending_gpu": "only cpu and memory count as resources; reported as a scheduling constraint",
    "pending_too_many_pods": "reported as a scheduling constraint instead of missing capacity",
    "ok_scheduled_after_scale_up": "old FailedScheduling events count after the pod got a node",
    "two_containers_crash": "two findings share one ID",
    "crd_two_deprecated": "two findings share one ID",
    "pvc_missing_class": "a PVC whose StorageClass does not exist is skipped",
    "pvc_ebs_stuck": "a stuck EBS volume is skipped when the EBS CSI driver is installed",
    "ok_svc_scaled_to_zero": "a Service of a workload scaled to 0 on purpose is reported",
    "ok_svc_new": "no grace period for a Service that was just created",
    "ok_nodegroup_updating": "a nodegroup that is being created or updated is reported",
    "ok_access_entries": "a missing aws-auth is reported although access entries replace it",
    "ok_aws_auth_forbidden": "a 403 when reading aws-auth is reported as 'missing entirely'",
    "ok_prefix_delegation": "nodes with prefix delegation may run more pods than the table says",
}


@dataclass
class Sim:
    rng: random.Random
    world: World = field(default_factory=World)
    aws: AwsSnapshot = field(default_factory=lambda: AwsSnapshot(collected_at=datetime.now(UTC)))
    expected: set[Key] = field(default_factory=set)
    number: int = 0

    def name(self, base: str) -> str:
        self.number += 1
        return f"{base}-{self.number}"

    def expect(self, check: str, kind: str, name: str) -> None:
        self.expected.add((check, kind, name))

    # --- building blocks
    def node(self, **extra: Any) -> dict[str, Any]:
        name = self.name("ip-10-0-1") + ".eu-west-1.compute.internal"
        good = {"MemoryPressure": "False", "DiskPressure": "False", "PIDPressure": "False"}
        conditions = good | {"Ready": "True"} | extra.pop("conditions", {})
        labels = {
            "eks.amazonaws.com/nodegroup": "main",
            "node.kubernetes.io/instance-type": extra.pop("instance_type", "m5.xlarge"),
        } | extra.pop("labels", {})
        node = {
            "metadata": meta(name, labels=labels),
            "spec": extra,
            "status": {
                "conditions": [{"type": k, "status": v} for k, v in conditions.items()],
                "capacity": {"cpu": "4", "memory": "16Gi", "pods": "58"},
                "allocatable": {"cpu": "3920m", "memory": "14Gi", "pods": "58"},
            },
        }
        return self.world.add("V1Node", node)

    def workload(
        self,
        name: str,
        namespace: str = "shop",
        replicas: int = 2,
        available: int | None = None,
        kind: str = "Deployment",
        resources: bool = True,
        with_pods: bool = True,
    ) -> None:
        available = replicas if available is None else available
        limits = {"requests": {"cpu": "100m"}, "limits": {"memory": "256Mi"}} if resources else {}
        labels = {"app": name}
        status: dict[str, Any] = {"replicas": replicas}
        spec: dict[str, Any] = {
            "selector": {"matchLabels": labels},
            "template": {
                "metadata": {"labels": labels},
                "spec": {"containers": [{"name": "app", "image": "app:1", "resources": limits}]},
            },
        }
        if kind == "DaemonSet":
            status = {
                "currentNumberScheduled": replicas,
                "desiredNumberScheduled": replicas,
                "numberMisscheduled": 0,
                "numberReady": available,
                "numberAvailable": available,
            }
        else:
            spec["replicas"] = replicas
            if kind == "StatefulSet":
                spec["serviceName"] = name
            if available:  # the API leaves these fields out when they are 0
                status |= {"readyReplicas": available, "availableReplicas": available}
        self.world.add(
            f"V1{kind}", {"metadata": meta(name, namespace), "spec": spec, "status": status}
        )
        owner = ("ReplicaSet", f"{name}-7d9c5b6f8") if kind == "Deployment" else (kind, name)
        for _ in range(available if with_pods else 0):
            self.pod(self.name(name), namespace, labels=labels, owner=owner)

    def pod(
        self,
        name: str,
        namespace: str = "shop",
        containers: list[dict[str, Any]] | None = None,
        phase: str = "Running",
        node: str | None = "",
        labels: dict[str, str] | None = None,
        claim: str | None = None,
        owner: tuple[str, str] = ("ReplicaSet", "rs"),
        init: list[dict[str, Any]] | None = None,
    ) -> str:
        if node == "":
            node = self.rng.choice(self.world.objects["V1Node"])["metadata"]["name"]
        statuses = [running("app")] if containers is None else containers
        reference = {"apiVersion": "v1", "kind": owner[0], "name": owner[1], "uid": "u"}
        spec: dict[str, Any] = {
            "containers": [{"name": c["name"], "image": c["image"]} for c in statuses]
            or [{"name": "app", "image": "app:1"}]
        }
        if node:
            spec["nodeName"] = node
        if claim:
            spec["volumes"] = [{"name": "data", "persistentVolumeClaim": {"claimName": claim}}]
        status: dict[str, Any] = {"phase": phase}
        if statuses:
            status["containerStatuses"] = statuses
        if init:
            status["initContainerStatuses"] = init
            spec["initContainers"] = [{"name": c["name"], "image": c["image"]} for c in init]
        details = meta(name, namespace, labels=labels or {}, ownerReferences=[reference])
        self.world.add("V1Pod", {"metadata": details, "spec": spec, "status": status})
        return name

    def service(
        self, name: str, addresses: int, namespace: str = "shop", age_s: float = 86400, **spec: Any
    ) -> None:
        details = {"type": "ClusterIP", "clusterIP": "172.20.0.9", "selector": {"app": name}} | spec
        status = {"loadBalancer": details.pop("load_balancer", {})}
        service = {"metadata": meta(name, namespace, age_s), "spec": details, "status": status}
        self.world.add("V1Service", service)
        endpoints: dict[str, Any] = {"metadata": meta(name, namespace, age_s)}
        if addresses:
            ips = [{"ip": f"10.0.1.{i + 1}"} for i in range(addresses)]
            endpoints["subsets"] = [{"addresses": ips}]
        self.world.add("V1Endpoints", endpoints)

    def pvc(self, storage_class: str, phase: str = "Pending", age_s: float = 3600) -> str:
        name = self.name("data")
        claim = {
            "metadata": meta(name, "shop", age_s),
            "spec": {"storageClassName": storage_class, "accessModes": ["ReadWriteOnce"]},
            "status": {"phase": phase},
        }
        self.world.add("V1PersistentVolumeClaim", claim)
        return name

    def event(self, pod: str, namespace: str, event: dict[str, Any]) -> None:
        reason = event["reason"]
        at = ago(event["minutes_ago"] * 60)
        result: dict[str, Any] = {
            "metadata": meta(self.name("event"), namespace),
            "involvedObject": {"kind": "Pod", "name": pod, "namespace": namespace},
            "reason": reason,
            "message": event["message"],
            "type": event["type"],
        }
        if reason in ("FailedScheduling", "Scheduled"):
            result["eventTime"] = at.replace("Z", ".000000Z")  # the scheduler sets only this one
        else:
            result |= {"lastTimestamp": at, "count": max(event["count"], 1)}
        self.world.add("CoreV1Event", result)

    def crd(self, *versions: tuple[str, bool]) -> str:
        plural = self.name("widgets")
        name = f"{plural}.example.com"
        listed = [
            {"name": v, "served": True, "storage": not old, "deprecated": old}
            for v, old in versions
        ]
        spec = {
            "group": "example.com",
            "scope": "Namespaced",
            "names": {"kind": "Widget", "plural": plural},
            "versions": listed,
        }
        self.world.add("V1CustomResourceDefinition", {"metadata": meta(name), "spec": spec})
        return name

    def find(self, kind: str, name: str) -> dict[str, Any]:
        return next(o for o in self.world.objects[kind] if o["metadata"]["name"] == name)


def running(name: str, image: str = "app:1") -> dict[str, Any]:
    return status_json(
        {"name": name, "image": image, "ready": True, "restart_count": 0, "state": "running"}
    )


def status_json(c: dict[str, Any]) -> dict[str, Any]:
    """A containerStatuses entry, from the flat form that the cases use."""
    state: dict[str, Any] = {}
    if c["state"] == "running":
        state = {"startedAt": ago(3600)}
    elif c["state"] == "waiting":
        state = {"reason": c["reason"]} | ({"message": c["message"]} if c["message"] else {})
    else:
        state = {"reason": c["reason"], "exitCode": c["exit_code"], "finishedAt": ago(60)}
    last = {}
    if c.get("last_reason"):
        last = {"terminated": {"reason": c["last_reason"], "exitCode": c["last_exit_code"]}}
    return {
        "name": c["name"],
        "image": c["image"],
        "imageID": "",
        "ready": c["ready"],
        "restartCount": c["restart_count"],
        "state": {c["state"]: state},
        "lastState": last,
    }


def crashing(name: str) -> dict[str, Any]:
    return status_json(
        {
            "name": name,
            "image": "app:1",
            "ready": False,
            "restart_count": 9,
            "state": "waiting",
            "reason": "CrashLoopBackOff",
            "message": "back-off 5m0s restarting failed container",
            "last_reason": "Error",
            "last_exit_code": 1,
        }
    )


def add_case(sim: Sim, situation: str, case: Case) -> None:
    """Adds a pod written by the local model. A person decided what it should lead to."""
    raw = case["pod"]
    containers = raw["containers"] + raw["init_containers"]
    name = sim.pod(
        sim.name(raw["name"]),
        raw["namespace"],
        containers=[status_json(c) for c in raw["containers"]],
        init=[status_json(c) for c in raw["init_containers"]],
        phase=raw["phase"],
        node="" if raw["node_name"] else None,
        owner=(raw["owner_kind"], raw["owner_name"] or "owner"),
    )
    for container in containers:
        if container["log"]:
            sim.world.logs[(raw["namespace"], name, container["name"])] = container["log"]
    for event in case["events"]:
        sim.event(name, raw["namespace"], event)
    for check in SITUATIONS[situation].expect:
        sim.expect(check, "Pod", name)


# --- cluster-level situations. "ok_" means healthy: nothing may be reported.
def node_not_ready(sim: Sim) -> None:
    status = sim.rng.choice(["False", "Unknown"])
    node = sim.node(conditions={"Ready": status})
    sim.expect("node.notready", "Node", node["metadata"]["name"])


def node_pressure(sim: Sim) -> None:
    kind = sim.rng.choice(["MemoryPressure", "DiskPressure", "PIDPressure"])
    node = sim.node(conditions={kind: "True"})
    sim.expect("node.notready", "Node", node["metadata"]["name"])


def ok_node_cordoned(sim: Sim) -> None:
    sim.node(unschedulable=True)


def svc_wrong_selector(sim: Sim) -> None:
    name = sim.name("cart")
    sim.workload(name)
    sim.service(name, 0, selector={"app": f"{name}-typo"})
    sim.expect("svc.noendpoints", "Service", name)


def ok_svc_external(sim: Sim) -> None:
    sim.service(
        sim.name("db"), 0, type="ExternalName", externalName="db.example.com", selector=None
    )


def ok_svc_scaled_to_zero(sim: Sim) -> None:
    name = sim.name("seasonal")
    sim.workload(name, replicas=0)
    sim.service(name, 0)


def ok_svc_new(sim: Sim) -> None:
    name = sim.name("fresh")
    sim.workload(name, available=0)
    sim.service(name, 0, age_s=5)


def lb_stuck(sim: Sim) -> None:
    name = sim.name("public")
    sim.service(name, 2, type="LoadBalancer")
    sim.expect("eks.lb_controller", "Service", name)


def ok_lb(sim: Sim) -> None:
    ready = {"ingress": [{"hostname": "x.elb.amazonaws.com"}]}
    sim.service(sim.name("public"), 2, type="LoadBalancer", load_balancer=ready)
    sim.service(sim.name("public"), 2, type="LoadBalancer", age_s=5)


def pvc_no_provisioner(sim: Sim) -> None:
    sim.expect("pvc.unbound", "PersistentVolumeClaim", sim.pvc("nfs"))


def pvc_missing_class(sim: Sim) -> None:
    sim.expect("pvc.unbound", "PersistentVolumeClaim", sim.pvc("does-not-exist"))


def pvc_ebs_stuck(sim: Sim) -> None:
    claim = sim.pvc("gp3")
    sim.pod(sim.name("db"), containers=[], phase="Pending", node=None, claim=claim)
    sim.expect("pvc.unbound", "PersistentVolumeClaim", claim)


def pvc_no_ebs_driver(sim: Sim) -> None:
    claim = sim.pvc("gp3")
    sim.pod(sim.name("db"), containers=[], phase="Pending", node=None, claim=claim)
    for kind in ("V1Deployment", "V1Pod"):
        kept = [o for o in sim.world.objects[kind] if "ebs-csi" not in o["metadata"]["name"]]
        sim.world.objects[kind] = kept
    sim.expect("eks.ebs_csi", "PersistentVolumeClaim", claim)


def ok_pvc(sim: Sim) -> None:
    sim.pvc("gp3", phase="Bound")
    sim.pvc("nfs", age_s=5)  # new
    sim.pvc("local", age_s=3600)  # waits for its first consumer


def no_resources(sim: Sim) -> None:
    name = sim.name("batch")
    kind = sim.rng.choice(["Deployment", "StatefulSet", "DaemonSet"])
    sim.workload(name, kind=kind, resources=False)
    sim.expect("workload.noresources", kind, name)


def coredns_down(sim: Sim) -> None:
    status = sim.find("V1Deployment", "coredns")["status"]
    status.pop("readyReplicas")
    status.pop("availableReplicas")
    sim.expect("dns.coredns", "Deployment", "coredns")


def crd_deprecated(sim: Sim) -> None:
    name = sim.crd(("v1beta1", True), ("v1", False))
    sim.expect("api.deprecated", "CustomResourceDefinition", name)


def crd_two_deprecated(sim: Sim) -> None:
    name = sim.crd(("v1alpha1", True), ("v1beta1", True), ("v1", False))
    sim.expect("api.deprecated", "CustomResourceDefinition", name)


def ok_crd(sim: Sim) -> None:
    sim.crd(("v1beta1", False), ("v1", False))


def two_containers_crash(sim: Sim) -> None:
    name = sim.pod(sim.name("pair"), containers=[crashing("app"), crashing("proxy")])
    sim.expect("pod.crashloop", "Pod", name)


def subnet_low(sim: Sim) -> None:
    subnet = sim.name("subnet")
    sim.aws.subnets.append(
        SubnetInfo(subnet_id=subnet, available_ip_address_count=sim.rng.randint(0, 19))
    )
    sim.expect("eks.cni.ip_exhaustion", "Subnet", subnet)


def ok_prefix_delegation(sim: Sim) -> None:
    node = sim.node(instance_type="m5.large")
    node["status"]["capacity"]["pods"] = node["status"]["allocatable"]["pods"] = "110"
    for _ in range(35):
        sim.pod(sim.name("dense"), node=node["metadata"]["name"])


def nodegroup_degraded(sim: Sim) -> None:
    name = sim.name("group")
    status = sim.rng.choice(["DEGRADED", "CREATE_FAILED", "DELETE_FAILED"])
    sim.aws.nodegroups.append(NodegroupInfo(name=name, status=status))
    sim.expect("eks.nodegroup", "EksNodegroup", name)


def ok_nodegroup_updating(sim: Sim) -> None:
    status = sim.rng.choice(["CREATING", "UPDATING"])
    sim.aws.nodegroups.append(NodegroupInfo(name=sim.name("group"), status=status))


def node_of_deleted_group(sim: Sim) -> None:
    node = sim.node(labels={"eks.amazonaws.com/nodegroup": "deleted"})
    sim.expect("eks.nodegroup", "Node", node["metadata"]["name"])


def ok_node_self_managed(sim: Sim) -> None:
    node = sim.node()
    del node["metadata"]["labels"]["eks.amazonaws.com/nodegroup"]


def irsa(sim: Sim, exists: bool) -> str:
    name = sim.name("uploader")
    arn = f"arn:aws:iam::111122223333:role/{name}"
    sim.aws.iam_roles[arn] = IamRoleInfo(arn=arn, exists=exists)
    note = {"eks.amazonaws.com/role-arn": arn}
    sim.world.add("V1ServiceAccount", {"metadata": meta(name, "shop", annotations=note)})
    return name


def irsa_role_missing(sim: Sim) -> None:
    sim.expect("eks.irsa", "ServiceAccount", irsa(sim, exists=False))


def ok_irsa(sim: Sim) -> None:
    irsa(sim, exists=True)


def aws_auth_role_missing(sim: Sim) -> None:
    role = "arn:aws:iam::111122223333:role/second"
    sim.aws.nodegroups.append(NodegroupInfo(name="second", status="ACTIVE", role_arn=role))
    sim.expect("eks.auth", "ConfigMap", "aws-auth")


def ok_access_entries(sim: Sim) -> None:
    sim.world.aws_auth = None


def ok_aws_auth_forbidden(sim: Sim) -> None:
    sim.world.aws_auth, sim.world.aws_auth_status = None, 403


def version_in_extended_support(sim: Sim) -> None:
    sim.aws.version_support = VersionSupportInfo(
        version_status="EXTENDED_SUPPORT",
        end_of_standard_support=date(2020, 1, 1),
        end_of_extended_support=date(2099, 1, 1),
    )
    sim.expect("eks.version", "EksCluster", "sim")


CLUSTER_SITUATIONS: dict[str, Callable[[Sim], Any]] = {
    f.__name__: f
    for f in (
        node_not_ready, node_pressure, ok_node_cordoned, svc_wrong_selector, ok_svc_external,
        ok_svc_scaled_to_zero, ok_svc_new, lb_stuck, ok_lb, pvc_no_provisioner, pvc_missing_class,
        pvc_ebs_stuck, pvc_no_ebs_driver, ok_pvc, no_resources, coredns_down, crd_deprecated,
        crd_two_deprecated, ok_crd, two_containers_crash, subnet_low, ok_prefix_delegation,
        nodegroup_degraded, ok_nodegroup_updating, node_of_deleted_group, ok_node_self_managed,
        irsa_role_missing, ok_irsa, aws_auth_role_missing, ok_access_entries,
        ok_aws_auth_forbidden, version_in_extended_support,
    )
}  # fmt: skip
# Each of these takes away what another one needs, so a cluster gets at most one of each group.
CONFLICTS = (
    {"pvc_no_ebs_driver", "pvc_ebs_stuck"},
    {"aws_auth_role_missing", "ok_access_entries", "ok_aws_auth_forbidden"},
)


def load_cases() -> dict[str, list[Case]]:
    return {p.stem: json.loads(p.read_text()) for p in sorted(CASES_DIR.glob("*.json"))}


def healthy_cluster(rng: random.Random) -> Sim:
    sim = Sim(rng)
    for _ in range(rng.randint(3, 8)):
        sim.node()
    nodes = len(sim.world.objects["V1Node"])
    sim.workload("coredns", "kube-system")
    sim.workload("ebs-csi-controller", "kube-system")
    sim.workload("aws-load-balancer-controller", "kube-system")
    sim.workload("aws-node", "kube-system", replicas=nodes, kind="DaemonSet")
    for _ in range(rng.randint(1, 6)):
        name = sim.name(rng.choice(["web", "api", "worker", "search"]))
        replicas = rng.randint(1, 4)
        sim.workload(name, replicas=replicas, kind=rng.choice(["Deployment", "StatefulSet"]))
        sim.service(name, replicas)
    for name, provisioner, mode in (
        ("gp3", "ebs.csi.aws.com", "WaitForFirstConsumer"),
        ("nfs", "example.com/nfs", "Immediate"),
        ("local", "example.com/local", "WaitForFirstConsumer"),
    ):
        sim.world.add(
            "V1StorageClass",
            {"metadata": meta(name), "provisioner": provisioner, "volumeBindingMode": mode},
        )
    role = "arn:aws:iam::111122223333:role/main"
    sim.world.aws_auth = {
        "metadata": meta("aws-auth", "kube-system"),
        "data": {"mapRoles": f"- rolearn: {role}\n  username: x\n  groups: [system:nodes]\n"},
    }
    sim.aws.cluster = EksClusterInfo(name="sim", version="1.34", status="ACTIVE", arn="arn:sim")
    sim.aws.nodegroups = [NodegroupInfo(name="main", status="ACTIVE", role_arn=role)]
    sim.aws.subnets = [SubnetInfo(subnet_id="subnet-main", available_ip_address_count=4000)]
    sim.aws.version_support = VersionSupportInfo(
        version_status="STANDARD_SUPPORT",
        end_of_standard_support=date(2098, 1, 1),
        end_of_extended_support=date(2099, 1, 1),
    )
    return sim


@dataclass
class Result:
    situations: list[str]
    missed: set[Key]
    unexpected: set[Key]
    duplicate_ids: set[Key]
    changed_input: bool

    @property
    def right(self) -> bool:
        return not (self.missed or self.unexpected or self.duplicate_ids or self.changed_input)


def run(situations: list[str], seed: int, cases: dict[str, list[Case]]) -> Result:
    """One cluster with these situations. The same seed always gives the same cluster."""
    rng = random.Random(seed)
    sim = healthy_cluster(rng)
    for situation in situations:
        if situation in CLUSTER_SITUATIONS:
            CLUSTER_SITUATIONS[situation](sim)
        else:
            add_case(sim, situation, rng.choice(cases[situation]))
    snapshot = Snapshot(cluster=collect(sim.world), aws=sim.aws)
    before = snapshot.model_dump_json()
    findings = [finding for check in CHECKS for finding in check.run(snapshot)]
    keys = {(f.check_id, f.resource.kind, f.resource.name): f.id for f in findings}
    counts = Counter(f.id for f in findings)
    return Result(
        situations=situations,
        missed=sim.expected - set(keys),
        unexpected=set(keys) - sim.expected,
        duplicate_ids={key for key, finding_id in keys.items() if counts[finding_id] > 1},
        changed_input=snapshot.model_dump_json() != before,
    )


def random_situations(rng: random.Random, names: list[str]) -> list[str]:
    chosen = rng.sample(names, rng.randint(0, min(12, len(names))))
    for group in CONFLICTS:
        for extra in [s for s in chosen if s in group][1:]:
            chosen.remove(extra)
    return chosen


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--clusters", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--include-known-gaps", action="store_true")
    args = parser.parse_args()
    cases = load_cases()
    names = [
        n for n in [*CLUSTER_SITUATIONS, *cases] if args.include_known_gaps or n not in KNOWN_GAPS
    ]
    started = time.monotonic()
    wrong = 0
    used: Counter[str] = Counter()
    problems: Counter[tuple[str, str]] = Counter()
    for seed in range(args.seed, args.seed + args.clusters):
        result = run(random_situations(random.Random(seed), names), seed, cases)
        used.update(result.situations)
        if not result.right:
            wrong += 1
            problems.update(("missed", key[0]) for key in result.missed)
            problems.update(("unexpected", key[0]) for key in result.unexpected)
            problems.update(("duplicate ID", key[0]) for key in result.duplicate_ids)
            if wrong <= 5:
                print(f"seed {seed}: {result}")
    seconds = time.monotonic() - started
    print(f"{args.clusters} clusters, {sum(used.values())} situations ({len(used)} kinds), "
          f"{wrong} clusters wrong, {seconds:.0f}s")  # fmt: skip
    for (problem, check), count in problems.most_common():
        print(f"  {count:5} {problem}: {check}")


if __name__ == "__main__":
    main()
