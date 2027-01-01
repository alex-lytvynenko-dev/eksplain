"""job.failed: a Job that gave up, or a CronJob whose latest finished run failed.

A Job has the condition `Failed` once Kubernetes stops retrying it. Jobs of a CronJob are
judged together: only the newest finished one counts, so a later success clears the
finding. A failed Job without a CronJob is reported for 7 days.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from eksplain.checks.base import Snapshot
from eksplain.checks.common import finding
from eksplain.collectors.k8s_snapshot import ConditionInfo, JobInfo
from eksplain.models import Category, Finding, ResourceRef, Severity

CHECK_ID = "job.failed"
_REMEMBERED = timedelta(days=7)


def _condition(job: JobInfo, type_: str) -> ConditionInfo | None:
    return next((c for c in job.conditions if c.type == type_ and c.status == "True"), None)


def _created(job: JobInfo) -> datetime:
    return job.creation_timestamp or datetime.min.replace(tzinfo=UTC)


class JobFailedCheck:
    id = CHECK_ID
    title = "Job or CronJob failed"
    category = Category.WORKLOAD
    needs = "jobs"

    def run(self, snapshot: Snapshot) -> list[Finding]:
        latest: dict[tuple[str, str], JobInfo] = {}  # CronJob -> its newest finished Job
        alone: list[JobInfo] = []
        for job in snapshot.cluster.jobs or []:
            if not (_condition(job, "Failed") or _condition(job, "Complete")):
                continue
            if job.cronjob is None:
                if snapshot.cluster.collected_at - _created(job) <= _REMEMBERED:
                    alone.append(job)
                continue
            key = (job.namespace, job.cronjob)
            if key not in latest or _created(job) > _created(latest[key]):
                latest[key] = job
        suspended = {(c.namespace, c.name) for c in snapshot.cluster.cronjobs or [] if c.suspended}

        findings: list[Finding] = []
        for job in alone + [j for key, j in latest.items() if key not in suspended]:
            failed = _condition(job, "Failed")
            if failed is None:
                continue
            kind, name = ("CronJob", job.cronjob) if job.cronjob else ("Job", job.name)
            reason = failed.reason or "Unknown"
            evidence: dict[str, object] = {
                "job": job.name,
                "reason": reason,
                "message": failed.message,
            }
            subject = f"The last run of CronJob '{name}'" if job.cronjob else f"Job '{name}'"
            findings.append(
                finding(
                    CHECK_ID,
                    self.title,
                    self.category,
                    Severity.HIGH if job.cronjob else Severity.MEDIUM,
                    ResourceRef(kind=kind, namespace=job.namespace, name=name),
                    evidence,
                    f"{subject} failed ({reason}), so its work was not done.",
                    "Read `kubectl describe job <job>` and the log of its last pod, fix the "
                    "cause, and run it again.",
                )
            )
        return findings


check = JobFailedCheck()
