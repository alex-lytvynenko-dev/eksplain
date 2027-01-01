import { useEffect, useState } from 'react'

type Theme = 'dark' | 'light'

const KEY = 'eksplain-theme'

// Storage can be blocked in private windows; the theme then lasts until the page is closed.
function saved(): Theme | null {
  try {
    const value = localStorage.getItem(KEY)
    return value === 'dark' || value === 'light' ? value : null
  } catch {
    return null
  }
}

const initial = (): Theme =>
  saved() ?? (matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark')

// Called before the first render, so the page never flashes in the other theme.
export function applyTheme(theme: Theme = initial()): void {
  document.documentElement.dataset.theme = theme
}

export function useTheme(): [Theme, () => void] {
  const [theme, setTheme] = useState(initial)
  useEffect(() => applyTheme(theme), [theme])
  const toggle = () => {
    const next = theme === 'dark' ? 'light' : 'dark'
    try {
      localStorage.setItem(KEY, next)
    } catch {
      // Not saved; see above.
    }
    setTheme(next)
  }
  return [theme, toggle]
}
