from __future__ import annotations

from helpers import load_cluster_snapshot

from kdiag.checks.api_deprecated import KNOWN_DEPRECATED_BUILTIN_GVKS, check
from kdiag.checks.base import Snapshot
from kdiag.models import Severity


def test_served_deprecated_crd_version_detected_positive_fixture() -> None:
    cluster = load_cluster_snapshot("api_deprecated_positive")
    findings = check.run(Snapshot(cluster=cluster))

    assert len(findings) == 1
    finding = findings[0]
    assert finding.check_id == "api.deprecated"
    assert finding.severity == Severity.MEDIUM
    assert finding.resource.name == "widgets.kdiag.io"
    assert finding.evidence["deprecated_version"] == "v1alpha1"
    assert finding.evidence["served_versions"] == ["v1alpha1", "v1"]
    assert finding.evidence["example_instance_count"] == 2


def test_unserved_deprecated_version_not_flagged() -> None:
    """A deprecated version that is no longer served is not an active fault — only
    served+deprecated versions are flagged."""
    cluster = load_cluster_snapshot("api_deprecated_clean")
    findings = check.run(Snapshot(cluster=cluster))

    assert findings == []


def test_known_deprecated_builtin_gvk_table_shape() -> None:
    """Unit-tested-only scaffold (DECISIONS D21): verify the static table has the
    expected (apiVersion, kind) -> note shape and contains a few well-known entries,
    without being wired into any live collection path."""
    assert ("batch/v1beta1", "CronJob") in KNOWN_DEPRECATED_BUILTIN_GVKS
    assert ("policy/v1beta1", "PodDisruptionBudget") in KNOWN_DEPRECATED_BUILTIN_GVKS
    for (api_version, kind), note in KNOWN_DEPRECATED_BUILTIN_GVKS.items():
        assert "/" in api_version
        assert kind[0].isupper()
        assert isinstance(note, str) and note
