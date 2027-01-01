"""The downloadable report: the latest findings as JSON, CSV, Markdown or HTML."""

from __future__ import annotations

import csv
import html
import io
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel

from eksplain.models import FindingView


class ReportFormat(StrEnum):
    HTML = "html"
    MARKDOWN = "md"
    CSV = "csv"
    JSON = "json"


MEDIA_TYPES = {
    ReportFormat.HTML: "text/html; charset=utf-8",
    ReportFormat.MARKDOWN: "text/markdown; charset=utf-8",
    ReportFormat.CSV: "text/csv; charset=utf-8",
    ReportFormat.JSON: "application/json",
}


class Report(BaseModel):
    generated_at: datetime
    last_scan_at: datetime | None
    cluster_readable: bool | None
    cluster_error: str | None
    eks_cluster_name: str | None
    k8s_version: str | None
    health_score: int | None
    findings: list[FindingView]
    muted: list[FindingView]


def render(report: Report, fmt: ReportFormat) -> str:
    if fmt == ReportFormat.JSON:
        return report.model_dump_json(indent=2)
    if fmt == ReportFormat.CSV:
        return _csv(report)
    if fmt == ReportFormat.MARKDOWN:
        return _markdown(report)
    return _html(report)


def _when(value: datetime | None) -> str:
    return value.strftime("%Y-%m-%d %H:%M UTC") if value else "never"


def _where(finding: FindingView) -> str:
    resource = finding.resource
    scope = f"{resource.namespace}/" if resource.namespace else ""
    return f"{resource.kind} {scope}{resource.name}"


def _summary(report: Report) -> list[str]:
    lines = [f"Generated {_when(report.generated_at)}. Last scan: {_when(report.last_scan_at)}."]
    if report.eks_cluster_name:
        lines.append(f"EKS cluster: {report.eks_cluster_name}.")
    if report.k8s_version:
        lines.append(f"Kubernetes version: {report.k8s_version}.")
    # An unread cluster has no findings; it must not read as a clean report.
    if report.cluster_readable is None:
        lines.append("No scan has finished yet, so this report says nothing about the cluster.")
    elif not report.cluster_readable:
        lines.append(f"The cluster could not be read: {report.cluster_error}")
    else:
        lines.append(
            f"Health score: {report.health_score}/100. Open findings: "
            f"{len(report.findings)}. Muted: {len(report.muted)}."
        )
    return lines


def _cell(value: str) -> str:
    """Stop a spreadsheet from running cluster-controlled text as a formula."""
    return f"'{value}" if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value


def _csv(report: Report) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        [
            "severity",
            "title",
            "kind",
            "namespace",
            "name",
            "check_id",
            "first_seen",
            "muted",
            "mute_reason",
            "probable_cause",
            "remediation",
        ]
    )
    for f in [*report.findings, *report.muted]:
        row = [
            f.severity.value,
            f.title,
            f.resource.kind,
            f.resource.namespace or "",
            f.resource.name,
            f.check_id,
            f.first_seen.isoformat(),
            "yes" if f.mute else "no",
            (f.mute.reason if f.mute else None) or "",
            f.probable_cause,
            f.remediation,
        ]
        writer.writerow([_cell(value) for value in row])
    if report.cluster_readable is not True:
        writer.writerow(["", _summary(report)[-1]])
    return out.getvalue()


def _escape_markdown(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;")


def _markdown(report: Report) -> str:
    lines = ["# Eksplain report", ""]
    for line in _summary(report):
        lines += [_escape_markdown(line), ""]
    for heading, findings in (("Findings", report.findings), ("Muted", report.muted)):
        if not findings:
            continue
        lines += [f"## {heading}", ""]
        for f in findings:
            lines += [
                f"### {f.severity.value.upper()}: {_escape_markdown(f.title)}",
                "",
                f"{_escape_markdown(_where(f))}, first seen {_when(f.first_seen)}",
                "",
            ]
            if f.mute and f.mute.reason:
                lines += [f"Muted: {_escape_markdown(f.mute.reason)}", ""]
            lines += [
                f"**Cause:** {_escape_markdown(f.probable_cause)}",
                "",
                f"**Fix:** {_escape_markdown(f.remediation)}",
                "",
            ]
    return "\n".join(lines)


def _html(report: Report) -> str:
    e = html.escape
    parts = [
        '<!doctype html><html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<title>Eksplain report</title><style>",
        "body{font:15px/1.5 system-ui,sans-serif;max-width:52rem;margin:2rem auto;",
        "padding:0 1rem;color:#14252b}h1,h2{color:#0f4c5c}",
        "article{border-top:1px solid #d5dee0;padding:.75rem 0;break-inside:avoid}",
        "h3{margin:0;font-size:1rem}.where{color:#5b6d73;margin:.2rem 0}",
        ".sev{display:inline-block;min-width:5rem;text-transform:uppercase;font-size:.75rem}",
        ".critical,.high{color:#b3261e}.medium{color:#8a5a00}.low,.info{color:#5b6d73}",
        "p{white-space:pre-wrap;overflow-wrap:anywhere}",
        "</style></head><body><h1>Eksplain report</h1>",
        *[f"<p>{e(line)}</p>" for line in _summary(report)],
    ]
    for heading, findings in (("Findings", report.findings), ("Muted", report.muted)):
        if not findings:
            continue
        parts.append(f"<h2>{heading}</h2>")
        for f in findings:
            reason = f"<p><b>Muted:</b> {e(f.mute.reason)}</p>" if f.mute and f.mute.reason else ""
            parts.append(
                f'<article><h3><span class="sev {f.severity.value}">{f.severity.value}</span> '
                f"{e(f.title)}</h3>"
                f'<p class="where">{e(_where(f))}, first seen {_when(f.first_seen)}</p>{reason}'
                f"<p><b>Cause:</b> {e(f.probable_cause)}</p>"
                f"<p><b>Fix:</b> {e(f.remediation)}</p></article>"
            )
    parts.append("</body></html>")
    return "".join(parts)
