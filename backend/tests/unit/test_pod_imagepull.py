from __future__ import annotations

from helpers import load_cluster_snapshot

from eksplain.checks.base import Snapshot
from eksplain.checks.pod_imagepull import check
from eksplain.models import Severity


def test_imagepull_detected_positive_fixture() -> None:
    cluster = load_cluster_snapshot("pod_imagepull_positive")
    findings = check.run(Snapshot(cluster=cluster))

    assert len(findings) == 1
    finding = findings[0]
    assert finding.check_id == "pod.imagepull"
    assert finding.severity == Severity.HIGH
    assert finding.resource.name == "bad-image-pod"
    assert finding.evidence["image"] == "example.com/does-not-exist:latest"
    assert finding.evidence["waiting_reason"] == "ImagePullBackOff"


def test_healthy_pod_is_not_flagged() -> None:
    cluster = load_cluster_snapshot("pod_imagepull_clean")
    findings = check.run(Snapshot(cluster=cluster))

    assert findings == []
