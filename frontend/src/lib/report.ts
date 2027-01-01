// The downloaded report. It is built here, from the same problems the screens show, so that
// its titles, causes and steps are the same words. The backend's /api/export lists raw findings.
import type { ClusterSummaryResponse } from '../api/types'
import type { Problem } from './problems'
import { SEVERITY_NAME } from './severity'
import { plural } from './text'
import { dateTime } from './time'

export type ReportFormat = 'html' | 'md' | 'csv'

export const REPORT_TYPES: Record<ReportFormat, string> = {
  html: 'text/html;charset=utf-8',
  md: 'text/markdown;charset=utf-8',
  csv: 'text/csv;charset=utf-8',
}

export interface ReportData {
  generated: Date
  cluster: ClusterSummaryResponse
  problems: Problem[]
  muted: Problem[]
}

export function renderReport(format: ReportFormat, data: ReportData): string {
  return { html: toHtml, md: toMarkdown, csv: toCsv }[format](data)
}

function summary({ generated, cluster, problems, muted }: ReportData): string[] {
  const lastScan = cluster.last_scan_at ? dateTime(cluster.last_scan_at) : 'never'
  const lines = [`Made ${dateTime(generated.toISOString())}. Last scan: ${lastScan}.`]
  if (cluster.eks_cluster_name) lines.push(`EKS cluster: ${cluster.eks_cluster_name}.`)
  if (cluster.k8s_version) lines.push(`Kubernetes ${cluster.k8s_version}.`)
  // An unread cluster has no findings; it must not read as a clean report.
  if (cluster.cluster_readable === null) {
    lines.push('No scan has finished yet, so this report says nothing about the cluster.')
  } else if (!cluster.cluster_readable) {
    lines.push(`The cluster could not be read: ${cluster.cluster_error}`)
  } else {
    lines.push(
      `Health score: ${cluster.health_score}/100. ` +
        `${plural(problems.length, 'problem')}, ${muted.length} muted.`,
    )
  }
  return lines
}

const sections = ({ problems, muted }: ReportData) =>
  [
    { heading: 'Problems', list: problems },
    { heading: 'Muted', list: muted },
  ].filter((s) => s.list.length > 0)

const objects = (p: Problem) =>
  p.findings.map((f) => {
    const { kind, namespace, name } = f.resource
    return `${kind} ${namespace ? `${namespace}/` : ''}${name}`
  })

const firstSeen = (p: Problem) =>
  p.findings.map((f) => f.first_seen).reduce((a, b) => (Date.parse(a) <= Date.parse(b) ? a : b))

const muteReason = (p: Problem) =>
  [...new Set(p.findings.flatMap((f) => f.mute?.reason ?? []))].join('; ')

// The report leaves logs out, because it gets passed around and logs can hold secrets.
const cause = (p: Problem) => p.cause.replace(/ The last log lines below[^.]*\./, '')

// ---- HTML ----

const escapeHtml = (text: string) =>
  text.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`)

// Backticks mark code, as on screen.
const rich = (text: string) =>
  text
    .split('`')
    .map((part, i) => (i % 2 === 1 ? `<code>${escapeHtml(part)}</code>` : escapeHtml(part)))
    .join('')

const STYLE = `body{font:15px/1.5 system-ui,sans-serif;max-width:52rem;margin:2rem auto;
padding:0 1rem;color:#14252b}h1,h2{color:#0f4c5c}h3{margin:0;font-size:1.05rem}
article{border-top:1px solid #d5dee0;padding:.9rem 0}.where{color:#5b6d73;margin:.2rem 0}
.sev{display:inline-block;min-width:5rem;text-transform:uppercase;font-size:.75rem}
.critical,.high{color:#b3261e}.medium{color:#8a5a00}.low,.info{color:#5b6d73}
pre{background:#f1f5f6;padding:.5rem .7rem;white-space:pre-wrap;overflow-wrap:anywhere}
code{font-family:ui-monospace,monospace;font-size:.9em}li{break-inside:avoid}
p{overflow-wrap:anywhere}`

function problemHtml(p: Problem): string {
  const reason = muteReason(p)
  const steps = p.steps
    .map((s) => {
      const command = s.command ? `<pre><code>${escapeHtml(s.command)}</code></pre>` : ''
      return `<li>${rich(s.text)}${command}</li>`
    })
    .join('')
  return (
    `<article><h3><span class="sev ${p.severity}">${SEVERITY_NAME[p.severity]}</span> ` +
    `${rich(p.title)}</h3>` +
    `<p class="where">${escapeHtml(p.where)} · first seen ${escapeHtml(dateTime(firstSeen(p)))}</p>` +
    (reason ? `<p><b>Muted:</b> ${escapeHtml(reason)}</p>` : '') +
    `<p>${rich(cause(p))}</p><p><b>How to fix it</b></p><ol>${steps}</ol>` +
    `<p><b>Affected:</b> ${escapeHtml(objects(p).join(', '))}</p></article>`
  )
}

function toHtml(data: ReportData): string {
  return [
    '<!doctype html><html lang="en"><head><meta charset="utf-8">',
    '<meta name="viewport" content="width=device-width, initial-scale=1">',
    `<title>Eksplain report</title><style>${STYLE}</style></head><body>`,
    '<h1>Eksplain report</h1>',
    ...summary(data).map((line) => `<p>${escapeHtml(line)}</p>`),
    ...sections(data).map(
      ({ heading, list }) => `<h2>${heading}</h2>${list.map(problemHtml).join('')}`,
    ),
    '</body></html>',
  ].join('')
}

// ---- Markdown ----

// Text from the cluster must not turn into HTML where the Markdown is shown.
const safe = (text: string) => text.replaceAll('&', '&amp;').replaceAll('<', '&lt;')

function problemMarkdown(p: Problem): string[] {
  const reason = muteReason(p)
  return [
    `### ${SEVERITY_NAME[p.severity]}: ${safe(p.title)}`,
    '',
    `${safe(p.where)}, first seen ${dateTime(firstSeen(p))}`,
    '',
    ...(reason ? [`Muted: ${safe(reason)}`, ''] : []),
    safe(cause(p)),
    '',
    '**How to fix it**',
    '',
    ...p.steps.flatMap((s, i) => [
      `${i + 1}. ${safe(s.text)}`,
      ...(s.command ? ['', '   ```sh', `   ${s.command}`, '   ```'] : []),
    ]),
    '',
    `Affected: ${safe(objects(p).join(', '))}`,
    '',
  ]
}

function toMarkdown(data: ReportData): string {
  return [
    '# Eksplain report',
    '',
    ...summary(data).flatMap((line) => [safe(line), '']),
    ...sections(data).flatMap(({ heading, list }) => [
      `## ${heading}`,
      '',
      ...list.flatMap(problemMarkdown),
    ]),
  ].join('\n')
}

// ---- CSV ----

// Stops a spreadsheet from running text from the cluster as a formula.
const cell = (value: string) => {
  const inert = /^[=+\-@\t\r]/.test(value) ? `'${value}` : value
  return `"${inert.replaceAll('"', '""')}"`
}

const plain = (text: string) => text.replaceAll('`', '')

function toCsv(data: ReportData): string {
  const header = [
    'severity', 'problem', 'where', 'affected', 'first_seen', 'muted', 'mute_reason',
    'cause', 'how_to_fix',
  ]
  const rows = [...data.problems, ...data.muted].map((p) => [
    SEVERITY_NAME[p.severity],
    p.title,
    p.where,
    objects(p).join('\n'),
    firstSeen(p),
    p.findings[0].mute ? 'yes' : 'no',
    muteReason(p),
    plain(cause(p)),
    p.steps
      .map((s, i) => `${i + 1}. ${plain(s.text)}${s.command ? `\n${s.command}` : ''}`)
      .join('\n'),
  ])
  if (data.cluster.cluster_readable !== true) rows.push(['', summary(data).at(-1) ?? ''])
  return [header, ...rows].map((row) => row.map(cell).join(',')).join('\r\n')
}
