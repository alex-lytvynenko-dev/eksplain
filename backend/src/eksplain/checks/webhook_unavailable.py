"""webhook.unavailable: an admission webhook that must answer and cannot.

A webhook with `failurePolicy: Fail` whose Service does not exist or has no ready
endpoints makes the API server refuse every request the webhook covers. Webhooks that are
called by URL are not judged. One finding per webhook configuration. It is critical when
the webhook covers pods in every namespace, because then nothing new can start.
"""

from __future__ import annotations

from eksplain.checks.base import Snapshot
from eksplain.checks.common import finding
from eksplain.collectors.k8s_snapshot import WebhookInfo
from eksplain.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "webhook.unavailable"


class WebhookUnavailableCheck:
    id = CHECK_ID
    title = "Admission webhook has nothing to answer it"
    category = Category.WORKLOAD
    needs = "webhooks"

    def run(self, snapshot: Snapshot) -> list[Finding]:
        services = {(s.namespace, s.name) for s in snapshot.cluster.services}
        ready = {(e.namespace, e.name) for e in snapshot.cluster.endpoints if e.address_count > 0}
        broken: dict[tuple[str, str], list[WebhookInfo]] = {}
        for hook in snapshot.cluster.webhooks or []:
            if hook.failure_policy != "Fail" or not hook.service_name:
                continue
            if (hook.service_namespace, hook.service_name) in ready:
                continue
            broken.setdefault((hook.kind, hook.configuration), []).append(hook)

        findings: list[Finding] = []
        for (kind, name), hooks in broken.items():
            service = (hooks[0].service_namespace or "", hooks[0].service_name or "")
            state = "has no ready pods" if service in services else "does not exist"
            resources = sorted({r for hook in hooks for r in hook.resources})
            everywhere = any(
                not hook.namespace_selected and {"pods", "*", "*/*"} & set(hook.resources)
                for hook in hooks
            )
            evidence: dict[str, object] = {
                "webhooks": [hook.name for hook in hooks],
                "service": "/".join(service),
                "service_exists": service in services,
                "resources": resources,
            }
            findings.append(
                finding(
                    CHECK_ID,
                    self.title,
                    self.category,
                    Severity.CRITICAL if everywhere else Severity.HIGH,
                    ResourceRef(kind=kind, name=name),
                    evidence,
                    f"The Service {'/'.join(service)} behind webhook '{name}' {state}, and the "
                    f"webhook must answer, so Kubernetes refuses changes to "
                    f"{', '.join(resources) or 'what it covers'}.",
                    "Bring the webhook's workload back. If it was removed on purpose, delete "
                    "its webhook configuration.",
                )
            )
        return findings


check = WebhookUnavailableCheck()
