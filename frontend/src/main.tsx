import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'

import '@fontsource/ibm-plex-mono/latin-400.css'
import '@fontsource/ibm-plex-sans/latin-400.css'
import '@fontsource/ibm-plex-sans/latin-500.css'
import '@fontsource/ibm-plex-sans/latin-600.css'
import '@fontsource/jost/latin-500.css'

import { App } from './App.tsx'
import './index.css'
import { applyTheme } from './lib/theme'

applyTheme()

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // Findings/cluster data is refreshed via SSE push (useSSE.ts) rather than
      // aggressive polling; a short staleTime avoids redundant refetches on every
      // component mount while still picking up invalidations immediately.
      staleTime: 10_000,
      refetchOnWindowFocus: false,
    },
  },
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
)
