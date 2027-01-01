from __future__ import annotations

from helpers import NOW, snapshot_of

from eksplain.models import Category, Finding, ResourceRef, Severity, health_score
from eksplain.problems import assign_problems


def _finding(name: str, severity: Severity, kind: str = "Pod") -> Finding:
    resource = ResourceRef(kind=kind, namespace="shop", name=name)
    return Finding(
        id=Finding.make_id("pod.crashloop", resource),
        check_id="pod.crashloop",
        title="t",
        severity=severity,
        category=Category.WORKLOAD,
        resource=resource,
        probable_cause="c",
        remediation="r",
        docs_link="d",
        timestamp=NOW,
    )


def test_score_keeps_moving_on_a_badly_broken_cluster() -> None:
    many = [_finding(f"p{i}", Severity.CRITICAL) for i in range(20)]

    assert health_score([]) == 100
    assert health_score(many[:1]) == 75
    assert 0 < health_score(many) < health_score(many[1:])
    assert health_score([_finding("info", Severity.INFO)]) == 100


def test_pods_of_one_workload_count_once() -> None:
    pods = [
        {
            "name": f"web-7d9c5b6f8-{i}",
            "namespace": "shop",
            "phase": "Running",
            "owner_kind": "ReplicaSet",
            "owner_name": "web-7d9c5b6f8",
        }
        for i in range(3)
    ]
    findings = [_finding(str(p["name"]), Severity.HIGH) for p in pods]
    assign_problems(findings, snapshot_of(pods=pods).cluster)

    assert len({f.problem for f in findings}) == 1
    assert health_score(findings) == health_score(findings[:1]) == 88
