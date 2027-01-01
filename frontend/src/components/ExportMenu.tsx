import { useState } from 'react'

import { EXPORT_FORMATS, exportUrl, getAllFindings, getCluster, getMap } from '../api/client'
import { groupFindings, indexPods } from '../lib/problems'
import { renderReport, REPORT_TYPES, type ReportFormat } from '../lib/report'

function save(name: string, type: string, content: string) {
  const url = URL.createObjectURL(new Blob([content], { type }))
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  // Some browsers start the download after the click returns.
  setTimeout(() => URL.revokeObjectURL(url), 10_000)
}

async function download(format: ReportFormat) {
  const [cluster, active, muted, map] = await Promise.all([
    getCluster(),
    getAllFindings(false),
    getAllFindings(true),
    getMap().catch(() => undefined), // it only names the workloads
  ])
  const pods = indexPods(map)
  const generated = new Date()
  const content = renderReport(format, {
    generated,
    cluster,
    problems: groupFindings(active, pods),
    muted: groupFindings(muted, pods),
  })
  const stamp = generated.toISOString().slice(0, 16).replace(/[-:]/g, '').replace('T', '-')
  save(`eksplain-report-${stamp}.${format}`, REPORT_TYPES[format], content)
}

export function ExportMenu() {
  const [failed, setFailed] = useState(false)
  return (
    <details
      className="menu"
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) e.currentTarget.open = false
      }}
      onKeyDown={(e) => {
        if (e.key === 'Escape') e.currentTarget.open = false
      }}
    >
      <summary className="chip">Export</summary>
      {/* Safari drops focus on a mouse press, which would close the menu before the click. */}
      <ul onMouseDown={(e) => e.preventDefault()}>
        {EXPORT_FORMATS.map(({ format, label }) => (
          <li key={format}>
            {format === 'json' ? (
              <a href={exportUrl(format)} download>
                {label}
              </a>
            ) : (
              <button
                type="button"
                
                onClick={(e) => {
                  const menu = e.currentTarget.closest('details')!
                  menu.open = false
                  setFailed(false)
                  download(format).catch(() => {
                    setFailed(true)
                    menu.open = true
                  })
                }}
              >
                {label}
              </button>
            )}
          </li>
        ))}
        {failed && (
          <li role="alert" className="muted">
            The report could not be made. Try again.
          </li>
        )}
      </ul>
    </details>
  )
}
