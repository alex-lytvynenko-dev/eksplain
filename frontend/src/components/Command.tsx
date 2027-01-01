import { useEffect, useState } from 'react'

// navigator.clipboard exists only on https and localhost, and the dashboard is often opened
// by IP address, so fall back to the older way.
async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    const field = document.createElement('textarea')
    field.value = text
    field.style.position = 'fixed'
    field.style.opacity = '0'
    document.body.append(field)
    field.select()
    const copied = document.execCommand('copy')
    field.remove()
    return copied
  }
}

export function Command({ text }: { text: string }) {
  const [result, setResult] = useState<'Copied' | 'Press Ctrl+C' | null>(null)

  useEffect(() => {
    if (!result) return
    const timer = setTimeout(() => setResult(null), 1600)
    return () => clearTimeout(timer)
  }, [result])

  return (
    <div className="command">
      <code>
        {/* Break lines between words only, never inside a flag such as --previous. */}
        {text.split(' ').map((word, i) => (
          // eslint-disable-next-line react/no-array-index-key -- the words never reorder
          <span key={i}>
            {i > 0 && ' '}
            <span className="word">{word}</span>
          </span>
        ))}
      </code>
      <button
        type="button"
        aria-label={`Copy command: ${text}`}
        onClick={async (e) => {
          const button = e.currentTarget
          const copied = await copyText(text)
          button.focus()
          setResult(copied ? 'Copied' : 'Press Ctrl+C')
        }}
      >
        <span aria-live="polite">{result ?? 'Copy'}</span>
      </button>
    </div>
  )
}
