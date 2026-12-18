"""node.notready — detects a Node that is NotReady or under resource pressure.

Detection: node condition `Ready != "True"`, OR any of
`MemoryPressure`/`DiskPressure`/`PIDPressure == "True"`.

No live e2e scenario (DECISIONS D20): the VM's k3s cluster is a single node hosting
everything under test (moto, the backend, every other scenario) — forcing it
NotReady would be destructive to the shared environment. This check is
unit-fixture-only.
"""

from __future__ import annotations

from datetime import UTC, datetime

from kdiag.checks.base import Snapshot
from kdiag.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "node.notready"
DOCS_LINK = "docs/checks.md#nodenotready"
_PRESSURE_CONDITIONS = ("MemoryPressure", "DiskPressure", "PIDPressure")


class NodeNotReadyCheck:
    id = CHECK_ID
    title = "Node NotReady or under resource pressure"
    category = Category.NODE

    def run(self, snapshot: Snapshot) -> list[Finding]:
        findings: list[Finding] = []
        for node in snapshot.cluster.nodes:
            ready = node.conditions.get("Ready")
            pressure_issues = {
                condition: node.conditions[condition]
                for condition in _PRESSURE_CONDITIONS
                if node.conditions.get(condition) == "True"
            }
            if ready == "True" and not pressure_issues:
                continue

            resource = ResourceRef(kind="Node", name=node.name, uid=node.uid)
            evidence: dict[str, object] = {
                "ready_condition": ready,
                "pressure_conditions": pressure_issues,
                "all_conditions": node.conditions,
            }
            if ready != "True":
                probable_cause = (
                    f"Node '{node.name}' is reporting Ready={ready!r} — the kubelet has lost "
                    "contact or is otherwise unhealthy."
                )
            else:
                probable_cause = (
                    f"Node '{node.name}' is under resource pressure: {', '.join(pressure_issues)}."
                )
            findings.append(
                Finding(
                    id=Finding.make_id(CHECK_ID, resource),
                    check_id=CHECK_ID,
                    title=self.title,
                    severity=Severity.CRITICAL,
                    category=self.category,
                    resource=resource,
                    evidence=evidence,
                    probable_cause=probable_cause,
                    remediation=(
                        "Check kubelet/container-runtime health on the node (`kubectl describe "
                        "node <node>`, node system logs). For pressure conditions, free up "
                        "memory/disk/PIDs or replace/resize the node."
                    ),
                    docs_link=DOCS_LINK,
                    timestamp=datetime.now(UTC),
                )
            )
        return findings


check = NodeNotReadyCheck()
