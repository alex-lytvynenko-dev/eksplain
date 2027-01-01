"""The title of a problem, in the words of the dashboard's screens.

Mirrors the titles in frontend/src/lib/problems.ts. A browser test compares the two, so
change both together. A check without an entry here keeps its own title.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from eksplain.models import Finding


def _text(finding: Finding, key: str) -> str:
    value = finding.evidence.get(key)
    return "" if value is None else str(value)


def _count(value: Any) -> int:
    return len(value) if isinstance(value, list) else 0


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _node(name: str) -> str:
    return name.split(".")[0] if re.match(r"ip-[\d-]+\.", name) else name


def workload(finding: Finding) -> str:
    """The name of the workload (or object) the problem is about."""
    parts = (finding.problem or "").split("|")
    return parts[3] if len(parts) == 4 else finding.resource.name


Titler = Callable[[Finding, list[Finding]], str]


def _node_not_ready(f: Finding, _: list[Finding]) -> str:
    node = _node(f.resource.name)
    if _text(f, "ready_condition") != "True":
        return f"Node {node} is not ready"
    pressures = str(f.evidence.get("pressure_conditions", ""))
    what = "disk" if "Disk" in pressures else "memory" if "Memory" in pressures else "process IDs"
    return f"Node {node} is running out of {what}"


def _eks_version(f: Finding, _: list[Finding]) -> str:
    version = _text(f, "cluster_version")
    if f.evidence.get("addon"):
        return f"Add-on {_text(f, 'addon')} is too old for Kubernetes {version}"
    days = f.evidence.get("days_remaining")
    if f.evidence.get("past_standard_support") is True or not days:
        return f"Kubernetes {version} is past standard support"
    return f"Kubernetes {version} leaves standard support in {_plural(int(days), 'day')}"


def _ip_exhaustion(f: Finding, _: list[Finding]) -> str:
    if f.resource.kind == "Node":
        return f"Node {_node(f.resource.name)} has no IP address left for new pods"
    free = int(f.evidence.get("available_ip_address_count", 0))
    return f"Subnet {f.resource.name} has {free} free IP address{'' if free == 1 else 'es'} left"


def _nodegroup(f: Finding, _: list[Finding]) -> str:
    if f.resource.kind == "Node":
        return f"Node {_node(f.resource.name)} belongs to no known node group"
    state = "has a health issue" if _text(f, "status") == "ACTIVE" else "is not active"
    return f"Node group {f.resource.name} {state}"


def _hpa(f: Finding, _: list[Finding]) -> str:
    target = _text(f, "target")
    if _text(f, "condition") == "ScalingLimited":
        return f"{target} is at its largest size"
    return f"Autoscaler {f.resource.name} cannot scale {target}"


_TITLES: dict[str, Titler] = {
    "pod.crashloop": lambda f, _: f"{workload(f)} keeps crashing",
    "pod.oomkilled": lambda f, _: f"{workload(f)} ran out of memory",
    "pod.imagepull": lambda f, _: f"{workload(f)} cannot download its image",
    "pod.probes": lambda f, _: f"{workload(f)} keeps failing its liveness probe",
    "pod.pending.resources": lambda f, _: f"No node has room for {workload(f)}",
    "pod.pending.scheduling": lambda f, _: (
        f"Placement rules keep {workload(f)} off every node"
        if f.evidence.get("classified")
        else f"{workload(f)} cannot be placed on a node"
    ),
    "pvc.unbound": lambda f, _: f"Volume claim {f.resource.name} is still waiting for storage",
    "node.notready": _node_not_ready,
    "svc.noendpoints": lambda f, _: f"Service {f.resource.name} has nothing behind it",
    "dns.coredns": lambda f, _: (
        "Cluster DNS is missing"
        if f.evidence.get("deployment_present") is False
        else "Cluster DNS is not healthy"
    ),
    "workload.noresources": lambda f, every: (
        f"{f.resource.name} has no CPU or memory settings"
        if len(every) == 1
        else f"{len(every)} workloads have no CPU or memory settings"
    ),
    "api.deprecated": lambda f, _: (
        f"{_text(f, 'kind')} still offers the outdated version {_text(f, 'deprecated_version')}"
    ),
    "eks.version": _eks_version,
    "eks.cni.ip_exhaustion": _ip_exhaustion,
    "eks.auth": lambda f, _: (
        "The aws-auth access map cannot be read"
        if f.evidence.get("parse_error")
        else "aws-auth is missing "
        + _plural(_count(f.evidence.get("missing_role_arns")), "node role")
    ),
    "eks.irsa": lambda f, _: (
        f"Service account {f.resource.name} points to an IAM role that does not exist"
    ),
    "eks.nodegroup": _nodegroup,
    "eks.ebs_csi": lambda f, every: (
        f"Volume claim {f.resource.name} needs the EBS driver, which is not installed"
        if len(every) == 1
        else f"{len(every)} volume claims need the EBS driver, which is not installed"
    ),
    "eks.lb_controller": lambda f, _: f"Service {f.resource.name} has no public address",
    "deployment.rollout": lambda f, _: f"{workload(f)} is stuck rolling out",
    "job.failed": lambda f, _: (
        f"The last run of {f.resource.name} failed"
        if f.resource.kind == "CronJob"
        else f"Job {f.resource.name} failed"
    ),
    "hpa.unhealthy": _hpa,
    "ingress.broken": lambda f, _: f"Ingress {f.resource.name} cannot route traffic",
    "webhook.unavailable": lambda f, _: f"Webhook {f.resource.name} blocks changes",
    "eks.aws_unreachable": lambda f, _: "AWS did not answer in the last scan",
}

_KINDS = {
    "Pod": "pod",
    "Node": "node",
    "Service": "service",
    "ServiceAccount": "service account",
    "PersistentVolumeClaim": "volume claim",
    "Deployment": "workload",
    "StatefulSet": "workload",
    "DaemonSet": "workload",
}


def group(findings: list[Finding]) -> list[list[Finding]]:
    """Findings joined into problems, in the order their first findings came."""
    problems: dict[str, list[Finding]] = {}
    for finding in findings:
        problems.setdefault(finding.problem_key, []).append(finding)
    return list(problems.values())


def title(findings: list[Finding]) -> str:
    """The title of one problem."""
    first = findings[0]
    titler = _TITLES.get(first.check_id)
    return titler(first, findings) if titler else first.title


def where(findings: list[Finding]) -> str:
    """For example "shop, 3 pods"."""
    namespaces = list(dict.fromkeys(f.resource.namespace for f in findings if f.resource.namespace))
    kinds = {f.resource.kind for f in findings}
    kind = _KINDS.get(next(iter(kinds)), "object") if len(kinds) == 1 else "workload"
    shown = _plural(len(namespaces), "namespace") if len(namespaces) > 2 else ", ".join(namespaces)
    return ", ".join(part for part in (shown, _plural(len(findings), kind)) if part)
