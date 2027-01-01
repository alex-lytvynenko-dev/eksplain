import { useSyncExternalStore } from 'react'

// The same width as the phone layout in index.css.
const query = matchMedia('(max-width: 860px)')

const subscribe = (onChange: () => void) => {
  query.addEventListener('change', onChange)
  return () => query.removeEventListener('change', onChange)
}

export const useIsPhone = () => useSyncExternalStore(subscribe, () => query.matches)
