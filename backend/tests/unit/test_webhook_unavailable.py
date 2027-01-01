from __future__ import annotations

from helpers import snapshot_of

from eksplain.checks.webhook_unavailable import check
from eksplain.models import Severity


def _hook(**extra: object) -> dict[str, object]:
    return {
        "configuration": "policy",
        "kind": "ValidatingWebhookConfiguration",
        "name": "policy.example.com",
        "service_namespace": "policy",
        "service_name": "policy-svc",
        "resources": ["pods"],
    } | extra


def _endpoints(count: int) -> dict[str, object]:
    return {"name": "policy-svc", "namespace": "policy", "address_count": count}


def test_missing_service_for_all_pods_is_critical() -> None:
    [finding] = check.run(snapshot_of(webhooks=[_hook()]))

    assert finding.severity == Severity.CRITICAL
    assert finding.evidence["service_exists"] is False


def test_limited_webhook_is_high() -> None:
    [finding] = check.run(snapshot_of(webhooks=[_hook(namespace_selected=True)]))

    assert finding.severity == Severity.HIGH


def test_answering_ignored_and_url_webhooks_not_flagged() -> None:
    assert check.run(snapshot_of(webhooks=[_hook()], endpoints=[_endpoints(1)])) == []
    assert check.run(snapshot_of(webhooks=[_hook(failure_policy="Ignore")])) == []
    assert check.run(snapshot_of(webhooks=[_hook(service_name=None)])) == []
