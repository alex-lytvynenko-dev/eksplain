"""Sends new findings to a webhook.

The body is JSON. Its `text` field is a ready message, which is all a Slack incoming
webhook (and the services that accept its format) reads; `findings` carries the same
for programs. The webhook URL is a secret, so errors are reported without it.
"""

from __future__ import annotations

import asyncio
import json
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from eksplain import titles
from eksplain.config import settings
from eksplain.history import History
from eksplain.models import SEVERITY_ORDER, Finding, Severity

logger = structlog.get_logger(__name__)

# A fault that keeps coming and going is sent at most this often.
REPEAT_AFTER = timedelta(hours=6)
# Faults older than this (plus the delay) are no longer news: turning alerts on, or a
# long webhook outage, must not send everything at once.
NEWS_FOR = timedelta(hours=1)
_LINES = 20


class AlertStatus(BaseModel):
    configured: bool
    min_severity: Severity
    delay_seconds: int
    last_sent_at: datetime | None
    last_error: str | None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirected POST turns into a GET, which would count as delivered."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def post(url: str, payload: dict[str, Any]) -> None:
    """POST `payload` as JSON. Raises RuntimeError, with no URL in it, on failure."""
    if not url.startswith(("http://", "https://")):
        raise RuntimeError("the webhook URL must start with http:// or https://")
    try:
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json", "User-Agent": "eksplain"},
        )
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=10):
            pass
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"the webhook answered {exc.code}") from None
    except Exception as exc:
        raise RuntimeError(f"the webhook could not be reached ({type(exc).__name__})") from None


def _escape(text: str) -> str:
    """Slack's control characters, so that cluster text cannot mention a channel."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def message(findings: list[Finding], cluster: str | None) -> dict[str, Any]:
    """One line per problem, as the dashboard names them."""
    findings = sorted(findings, key=lambda f: SEVERITY_ORDER.index(f.severity))
    problems = titles.group(findings)
    where = f" in {cluster}" if cluster else ""
    count = "1 new problem" if len(problems) == 1 else f"{len(problems)} new problems"
    lines = [f"Eksplain found {count}{where}:"]
    for problem in problems[:_LINES]:
        lines.append(
            f"• [{problem[0].severity.value}] {titles.title(problem)} ({titles.where(problem)})"
        )
    if len(problems) > _LINES:
        lines.append(f"and {len(problems) - _LINES} more")
    text = _escape("\n".join(lines))
    if settings.public_url:
        text += f"\n{settings.public_url}"
    return {
        "text": text,
        "cluster": cluster,
        "problems": [
            {
                "title": titles.title(problem),
                "severity": problem[0].severity.value,
                "check_id": problem[0].check_id,
                "finding_ids": [f.id for f in problem],
            }
            for problem in problems
        ],
        "findings": [
            f.model_dump(
                mode="json",
                include={"id", "check_id", "title", "severity", "resource", "probable_cause"},
            )
            for f in findings
        ],
    }


class Alerter:
    def __init__(self) -> None:
        self.last_sent_at: datetime | None = None
        self.last_error: str | None = None
        self._task: asyncio.Task[None] | None = None

    def status(self) -> AlertStatus:
        return AlertStatus(
            configured=bool(settings.alert_webhook_url),
            min_severity=settings.alert_min_severity,
            delay_seconds=settings.alert_delay_seconds,
            last_sent_at=self.last_sent_at,
            last_error=self.last_error,
        )

    def notify(self, history: History, findings: list[Finding], cluster: str | None) -> None:
        """Send what is due, in the background: a slow webhook must not delay scans.
        What cannot be sent is tried again after the next scan."""
        if not settings.alert_webhook_url or (self._task and not self._task.done()):
            return
        self._task = asyncio.create_task(self._send_due(history, findings, cluster))

    async def wait(self) -> None:
        if self._task:
            await self._task

    async def send(self, payload: dict[str, Any]) -> bool:
        assert settings.alert_webhook_url
        try:
            await run_in_threadpool(post, settings.alert_webhook_url, payload)
        except RuntimeError as exc:
            self.last_error = str(exc)
            logger.warning("alert_failed", reason=str(exc))
            return False
        self.last_error = None
        self.last_sent_at = datetime.now(UTC)
        return True

    async def _send_due(
        self, history: History, findings: list[Finding], cluster: str | None
    ) -> None:
        try:
            now = datetime.now(UTC)
            delay = timedelta(seconds=settings.alert_delay_seconds)
            worst = SEVERITY_ORDER.index(settings.alert_min_severity)
            due = await run_in_threadpool(
                history.unsent,
                [f for f in findings if SEVERITY_ORDER.index(f.severity) <= worst],
                now - delay - NEWS_FOR,
                now - delay,
                now - REPEAT_AFTER,
            )
            if due and await self.send(message(due, cluster)):
                await run_in_threadpool(
                    history.mark_sent, sorted({f.problem_key for f in due}), now
                )
        except Exception:
            logger.error("alerting_failed", exc_info=True)
