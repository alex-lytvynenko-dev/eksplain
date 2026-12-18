import { Route, Routes } from 'react-router-dom'

import { useSSE } from './api/useSSE'
import { Layout } from './components/Layout'
import { FindingDetail } from './pages/FindingDetail'
import { Findings } from './pages/Findings'
import { Overview } from './pages/Overview'

export function App() {
  // Mounted once at the root so every page shares one EventSource connection and
  // benefits from live cache invalidation (SPEC §5: "Live update via SSE").
  useSSE()

  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Overview />} />
        <Route path="findings" element={<Findings />} />
        <Route path="findings/:id" element={<FindingDetail />} />
      </Route>
    </Routes>
  )
}
