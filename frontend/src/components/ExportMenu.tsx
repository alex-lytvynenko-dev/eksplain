import { EXPORT_FORMATS, exportUrl } from '../api/client'

export function ExportMenu() {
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
      <ul>
        {EXPORT_FORMATS.map(({ format, label }) => (
          <li key={format}>
            <a href={exportUrl(format)} download>
              {label}
            </a>
          </li>
        ))}
      </ul>
    </details>
  )
}
